import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import { spawn } from 'child_process';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const LIBRARY_ROOT = path.resolve(__dirname, '..', '..');
const APP_DIR = path.resolve(__dirname, '..');
const DATA_DIR = path.join(APP_DIR, '.data');
const SHA_CACHE_PATH = path.join(DATA_DIR, 'library_sha_cache.json');
const HF_STATUS_PATH = path.join(DATA_DIR, 'hf_sync_status.json');
const MISLABEL_LEDGER_PATH = path.join(DATA_DIR, 'mislabel_remediation_ledger.json');

function loadEnv() {
  const envPath = path.join(APP_DIR, '.env');
  if (!fs.existsSync(envPath)) return;
  for (const line of fs.readFileSync(envPath, 'utf8').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eq = trimmed.indexOf('=');
    if (eq > 0) {
      const key = trimmed.slice(0, eq).trim();
      const val = trimmed.slice(eq + 1).trim();
      if (!process.env[key]) process.env[key] = val;
    }
  }
}
loadEnv();

const REPO_ID = 'Diavlon/mcmaster-docs-library';
const TOKEN = process.env.HF_TOKEN;
if (!TOKEN) {
  console.error('Missing HF_TOKEN. Set it in search-app/.env or environment variables.');
  process.exit(1);
}
const ALLOWED_ROOT_DIRS = ['Past Papers', 'IAL Books', 'IGCSE Books', 'Cambridge Books'];

async function fetchWithRetry(url, options = {}, attempts = 8) {
  let lastErr;
  for (let i = 1; i <= attempts; i++) {
    try {
      const res = await fetch(url, options);
      if (res.status === 429 && i < attempts) {
        const retryAfter = Number(res.headers.get('retry-after') || 0);
        const waitMs = Math.max(retryAfter * 1000, 35000);
        console.log(`  [HF 429] Rate limited; waiting ${Math.round(waitMs / 1000)}s before retry ${i + 1}/${attempts}...`);
        await new Promise(r => setTimeout(r, waitMs));
        continue;
      }
      return res;
    } catch (err) {
      lastErr = err;
      if (i === attempts) throw err;
      await new Promise(r => setTimeout(r, i * 1500));
    }
  }
  throw lastErr;
}

function collectAllLocalFiles() {
  let results = [];
  for (const rootSub of ALLOWED_ROOT_DIRS) {
    const fullRootSub = path.join(LIBRARY_ROOT, rootSub);
    if (fs.existsSync(fullRootSub)) {
      results = results.concat(walkDir(fullRootSub));
    }
  }
  return results;
}

function walkDir(dirPath) {
  let results = [];
  const entries = fs.readdirSync(dirPath, { withFileTypes: true });
  for (const entry of entries) {
    if (entry.name.startsWith('.')) continue;
    if (/toaz\.info/i.test(entry.name)) continue;
    const fullPath = path.join(dirPath, entry.name);
    if (entry.isDirectory()) {
      results = results.concat(walkDir(fullPath));
    } else {
      const relPath = path.relative(LIBRARY_ROOT, fullPath).replace(/\\/g, '/');
      const stat = fs.statSync(fullPath);
      results.push({
        fullPath,
        relPath,
        size: stat.size
      });
    }
  }
  return results;
}

async function fetchAllRemoteFiles() {
  console.log('Fetching full remote file tree from Hugging Face...');
  const remoteMap = new Map();
  let nextUrl = `https://huggingface.co/api/datasets/${REPO_ID}/tree/main?recursive=true&limit=1000`;
  let page = 0;

  while (nextUrl) {
    page++;
    const res = await fetchWithRetry(nextUrl, {
      headers: { 'Authorization': `Bearer ${TOKEN}` }
    });
    if (!res.ok) {
      throw new Error(`Failed fetching remote tree page ${page} (${res.status}): ${await res.text()}`);
    }
    const items = await res.json();
    for (const item of items) {
      if (item.type === 'file') {
        remoteMap.set(item.path, {
          size: item.size,
          lfsOid: item.lfs ? item.lfs.oid : null,
          oid: item.oid
        });
      }
    }
    const linkHeader = res.headers.get('link');
    nextUrl = null;
    if (linkHeader) {
      const match = linkHeader.match(/<([^>]+)>;\s*rel="next"/);
      if (match) {
        nextUrl = match[1];
      }
    }
    console.log(`  Page ${page}: fetched ${items.length} entries (total files tracked: ${remoteMap.size})`);
  }
  return remoteMap;
}

async function ensureLfsObjectsUploaded(files, onUploaded, onUploadBegin) {
  const byOid = new Map();
  for (const f of files) {
    if (!byOid.has(f.oid)) {
      byOid.set(f.oid, f);
    }
  }
  const uniqueFiles = Array.from(byOid.values());
  const BATCH_SIZE = 500;

  let uploadedCount = 0;
  let alreadyPresentCount = 0;

  for (let i = 0; i < uniqueFiles.length; i += BATCH_SIZE) {
    const chunk = uniqueFiles.slice(i, i + BATCH_SIZE);
    let data = null;
    for (let attempt = 1; attempt <= 6; attempt++) {
      try {
        const res = await fetchWithRetry(`https://huggingface.co/datasets/${REPO_ID}.git/info/lfs/objects/batch`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${TOKEN}`,
            'Accept': 'application/vnd.git-lfs+json',
            'Content-Type': 'application/vnd.git-lfs+json'
          },
          body: JSON.stringify({
            operation: 'upload',
            transfers: ['basic'],
            objects: chunk.map(f => ({ oid: f.oid, size: f.size })),
            hash_algo: 'sha256'
          })
        });
        if (res.ok) {
          data = await res.json();
          break;
        }
        const text = await res.text();
        if (attempt === 6) throw new Error(`LFS batch request failed (${res.status}): ${text}`);
      } catch (err) {
        if (attempt === 6) throw err;
      }
      await new Promise(r => setTimeout(r, attempt * 1500));
    }
    const presentInChunk = chunk.length - ((data.objects || []).filter(obj => obj.actions && obj.actions.upload).length);
    alreadyPresentCount += presentInChunk;
    if (onUploaded && presentInChunk > 0) onUploaded(presentInChunk, 0);
    const toUpload = (data.objects || []).filter(obj => obj.actions && obj.actions.upload);

    const chunkUploadStart = Date.now();
    let chunkBytes = 0;

    if (toUpload.length > 0) {
      if (onUploadBegin) onUploadBegin();

      // Single sequential async disk prefetcher + continuous 48-worker sliding upload pool
      const MAX_PREFETCH_BYTES = 96 * 1024 * 1024;
      const MAX_PREFETCH_ITEMS = 64;
      const CONCURRENCY = 48;
      const readyQueue = [];
      let bufferedBytes = 0;
      let prefetcherDone = false;
      let producerWake = null;
      let consumerWakes = [];

      const wakeProducer = () => {
        if (producerWake) {
          const fn = producerWake;
          producerWake = null;
          fn();
        }
      };
      const wakeConsumers = () => {
        while (consumerWakes.length > 0) {
          const fn = consumerWakes.shift();
          fn();
        }
      };

      const prefetcher = (async () => {
        for (const obj of toUpload) {
          const fileMeta = byOid.get(obj.oid);
          while (readyQueue.length >= MAX_PREFETCH_ITEMS || (bufferedBytes >= MAX_PREFETCH_BYTES && readyQueue.length > 0)) {
            await new Promise(r => { producerWake = r; });
          }
          const fileBuf = await fs.promises.readFile(fileMeta.fullPath);
          bufferedBytes += fileBuf.length;
          readyQueue.push({ obj, fileMeta, fileBuf });
          wakeConsumers();
        }
        prefetcherDone = true;
        wakeConsumers();
      })();

      const worker = async () => {
        while (true) {
          if (readyQueue.length === 0) {
            if (prefetcherDone) return;
            await new Promise(r => consumerWakes.push(r));
            continue;
          }
          const item = readyQueue.shift();
          wakeProducer();
          const { obj, fileMeta, fileBuf } = item;
          const uploadAction = obj.actions.upload;
          const timeoutMs = Math.max(25000, Math.ceil(fileMeta.size / 120000) * 1000);

          try {
            for (let attempt = 1; attempt <= 6; attempt++) {
              try {
                const putRes = await fetchWithRetry(uploadAction.href, {
                  method: 'PUT',
                  headers: {
                    Connection: 'keep-alive',
                    ...(uploadAction.header || {})
                  },
                  body: fileBuf,
                  signal: AbortSignal.timeout(timeoutMs)
                });
                if (putRes.ok) {
                  await putRes.arrayBuffer();
                  break;
                }
                const errText = await putRes.text();
                if (attempt === 6) {
                  throw new Error(`LFS PUT failed for ${fileMeta.relPath} (${putRes.status}): ${errText}`);
                }
              } catch (err) {
                if (attempt === 6) throw err;
              }
              await new Promise(r => setTimeout(r, attempt * 1500));
            }
          } finally {
            bufferedBytes = Math.max(0, bufferedBytes - fileBuf.length);
            item.fileBuf = null;
            wakeProducer();
          }

          if (obj.actions.verify) {
            for (let attempt = 1; attempt <= 6; attempt++) {
              try {
                const verifyRes = await fetchWithRetry(obj.actions.verify.href, {
                  method: 'POST',
                  headers: {
                    Connection: 'keep-alive',
                    'Accept': 'application/vnd.git-lfs+json',
                    'Content-Type': 'application/vnd.git-lfs+json',
                    ...(obj.actions.verify.header || {})
                  },
                  body: JSON.stringify({ oid: obj.oid, size: obj.size }),
                  signal: AbortSignal.timeout(20000)
                });
                if (verifyRes.ok) {
                  await verifyRes.arrayBuffer();
                  break;
                }
                const errText = await verifyRes.text();
                if (attempt === 6) {
                  throw new Error(`LFS verify failed for ${fileMeta.relPath} (${verifyRes.status}): ${errText}`);
                }
              } catch (err) {
                if (attempt === 6) throw err;
              }
              await new Promise(r => setTimeout(r, attempt * 1500));
            }
          }

          uploadedCount++;
          chunkBytes += fileMeta.size;
          if (onUploaded) onUploaded(1, fileMeta.size);
        }
      };

      await Promise.all([
        prefetcher,
        ...Array.from({ length: Math.min(CONCURRENCY, toUpload.length) }, () => worker())
      ]);
    }

    const secElapsed = Math.max(0.5, (Date.now() - chunkUploadStart) / 1000);
    const mbps = ((chunkBytes * 8) / (1024 * 1024) / secElapsed).toFixed(2);
    console.log(`  LFS check [${Math.min(i + BATCH_SIZE, uniqueFiles.length)}/${uniqueFiles.length}]: ${alreadyPresentCount} already on HF, ${uploadedCount} newly uploaded (${mbps} Mbps)`);
  }
}

const XET_PYTHON_HELPER = `
import json, os, sys, time
from huggingface_hub.utils import build_hf_headers
from huggingface_hub.utils._xet import (
    XetTokenType,
    get_xet_session,
    xet_connection_info_refresh_url,
    xet_headers_without_auth,
)

repo_id, manifest_path = sys.argv[1], sys.argv[2]
with open(manifest_path, encoding="utf-8") as f:
    items = json.load(f)

headers = build_hf_headers(token=os.environ["HF_TOKEN"])
refresh_url = xet_connection_info_refresh_url(
    token_type=XetTokenType.WRITE,
    repo_id=repo_id,
    repo_type="dataset",
    revision="main",
)
xet_headers = xet_headers_without_auth(headers)
session = get_xet_session()
t0 = time.time()
last_emit = 0.0

def on_prog(*args):
    global last_emit
    report = args[-1] if args else None
    if report is None:
        return
    now = time.time()
    if now - last_emit >= 3.0:
        last_emit = now
        done_b = int(getattr(report, "total_bytes_completed", 0) or 0)
        tot_b = int(getattr(report, "total_bytes", 0) or 0)
        tx_done = int(getattr(report, "total_transfer_bytes_completed", 0) or 0)
        tx_tot = int(getattr(report, "total_transfer_bytes", 0) or 0)
        dt = max(0.5, now - t0)
        print("XET_JSON:" + json.dumps({
            "type": "progress",
            "doneBytes": done_b,
            "totalBytes": tot_b,
            "wireDoneBytes": tx_done,
            "wireTotalBytes": tx_tot,
            "effectiveMbps": round((done_b * 8) / (1024 * 1024) / dt, 2),
            "wireMbps": round((tx_done * 8) / (1024 * 1024) / dt, 2),
        }), flush=True)

handles = []
with session.new_upload_commit(
    token_refresh_url=refresh_url,
    token_refresh_headers=headers,
    custom_headers=xet_headers,
    progress_callback=on_prog,
) as commit:
    for it in items:
        handles.append(commit.start_upload_file(it["fullPath"], sha256=it["oid"]))

for h in handles:
    h.result()

dt = max(0.5, time.time() - t0)
tot_sz = sum(it["size"] for it in items)
print("XET_JSON:" + json.dumps({
    "type": "done",
    "files": len(items),
    "totalBytes": tot_sz,
    "elapsedSec": round(dt, 2),
    "effectiveMbps": round((tot_sz * 8) / (1024 * 1024) / dt, 2),
}), flush=True)
`.trim();

async function ensureXetObjectsUploaded(files, onUploaded, onUploadBegin) {
  const byOid = new Map();
  for (const f of files) {
    if (!byOid.has(f.oid)) {
      byOid.set(f.oid, f);
    }
  }
  const uniqueFiles = Array.from(byOid.values());
  if (uniqueFiles.length === 0) return;

  const totalChunkBytes = uniqueFiles.reduce((s, f) => s + f.size, 0);
  const manifestPath = path.join(DATA_DIR, 'xet_upload_batch.json');
  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.writeFileSync(manifestPath, JSON.stringify(uniqueFiles.map(f => ({
    fullPath: f.fullPath,
    oid: f.oid,
    size: f.size
  }))));

  if (onUploadBegin) onUploadBegin();

  let prevDoneBytes = 0;
  let prevDoneCount = 0;
  let spawnErrored = false;

  try {
    await new Promise((resolve, reject) => {
      const child = spawn(
        'uv',
        ['run', '--python', '3.12', '--with', 'huggingface_hub[hf_xet]', 'python', '-c', XET_PYTHON_HELPER, REPO_ID, manifestPath],
        {
          env: { ...process.env, HF_TOKEN: TOKEN, HF_HUB_DISABLE_PROGRESS_BARS: '1' },
          stdio: ['ignore', 'pipe', 'pipe']
        }
      );

      let stdoutBuf = '';
      let stderrTail = '';

      child.stdout.on('data', (chunk) => {
        stdoutBuf += chunk.toString('utf8');
        let nl;
        while ((nl = stdoutBuf.indexOf('\n')) >= 0) {
          const line = stdoutBuf.slice(0, nl).trim();
          stdoutBuf = stdoutBuf.slice(nl + 1);
          if (!line.startsWith('XET_JSON:')) continue;
          try {
            const msg = JSON.parse(line.slice(9));
            if (msg.type === 'progress') {
              const bytesDelta = Math.max(0, (msg.doneBytes || 0) - prevDoneBytes);
              prevDoneBytes = Math.max(prevDoneBytes, msg.doneBytes || 0);
              const estCount = totalChunkBytes > 0
                ? Math.min(files.length, Math.round((prevDoneBytes / totalChunkBytes) * files.length))
                : 0;
              const countDelta = Math.max(0, estCount - prevDoneCount);
              prevDoneCount += countDelta;
              if (onUploaded && (countDelta > 0 || bytesDelta > 0)) {
                onUploaded(countDelta, bytesDelta);
              }
              const wireMb = ((msg.wireDoneBytes || 0) / (1024 * 1024)).toFixed(1);
              const doneMb = (prevDoneBytes / (1024 * 1024)).toFixed(1);
              const totMb = (totalChunkBytes / (1024 * 1024)).toFixed(1);
              console.log(`  [Xet CAS] ${doneMb}/${totMb} MB logical | ${wireMb} MB wire (${msg.effectiveMbps} Mbps eff, ${msg.wireMbps} Mbps wire)`);
            } else if (msg.type === 'done') {
              const bytesDelta = Math.max(0, totalChunkBytes - prevDoneBytes);
              const countDelta = Math.max(0, files.length - prevDoneCount);
              prevDoneBytes = totalChunkBytes;
              prevDoneCount = files.length;
              if (onUploaded && (countDelta > 0 || bytesDelta > 0)) {
                onUploaded(countDelta, bytesDelta);
              }
              console.log(`  [Xet CAS] Batch complete: ${msg.files} unique files (${(msg.totalBytes / (1024 * 1024)).toFixed(1)} MB) in ${msg.elapsedSec}s (${msg.effectiveMbps} Mbps eff)`);
            }
          } catch { /* ignore parse errors */ }
        }
      });

      child.stderr.on('data', (chunk) => {
        stderrTail = (stderrTail + chunk.toString('utf8')).slice(-4000);
      });

      child.on('error', (err) => {
        spawnErrored = true;
        reject(err);
      });

      child.on('close', (code) => {
        if (code === 0) resolve();
        else reject(new Error(`Xet helper exited with code ${code}: ${stderrTail.trim()}`));
      });
    });
  } catch (err) {
    if (spawnErrored) {
      console.warn(`  [Xet fallback] Could not spawn uv (${err.message}); falling back to HTTP LFS...`);
      await ensureLfsObjectsUploaded(files, onUploaded, onUploadBegin);
    } else {
      throw err;
    }
  } finally {
    try { fs.unlinkSync(manifestPath); } catch { /* ignore */ }
  }
}

async function sendCommit(summary, operations) {
  const lines = [
    JSON.stringify({ key: 'header', value: { summary, description: '' } }),
    ...operations.map(op => JSON.stringify(op))
  ];
  const ndjson = lines.join('\n') + '\n';

  for (let attempt = 1; attempt <= 5; attempt++) {
    const res = await fetchWithRetry(`https://huggingface.co/api/datasets/${REPO_ID}/commit/main`, {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${TOKEN}`,
        'Content-Type': 'application/x-ndjson'
      },
      body: ndjson
    });

    if (res.ok) {
      const result = await res.json();
      console.log(`Committed: "${summary}" -> ${result.commitUrl || result.commitOid || 'OK'}`);
      return result;
    }
    const errText = await res.text();
    if (attempt === 5) {
      throw new Error(`Commit "${summary}" failed (${res.status}): ${errText}`);
    }
    console.log(`  Commit attempt ${attempt} returned ${res.status}, retrying in ${attempt * 2}s...`);
    await new Promise(r => setTimeout(r, attempt * 2000));
  }
}

async function main() {
  console.log('=== Starting Full 100% Library Verification & Sync with Hugging Face ===\n');

  const localFiles = collectAllLocalFiles();
  console.log(`Total local library files: ${localFiles.length}`);

  const remoteMap = await fetchAllRemoteFiles();
  console.log(`Total remote files on Hugging Face: ${remoteMap.size}\n`);

  // Load local SHA-256 cache from Past Papers to avoid re-reading 45+ GB from disk
  let shaCacheObj = { version: 1, files: {} };
  let shaCacheFiles = {};
  if (fs.existsSync(SHA_CACHE_PATH)) {
    try {
      shaCacheObj = JSON.parse(fs.readFileSync(SHA_CACHE_PATH, 'utf8'));
      shaCacheFiles = shaCacheObj.files || {};
    } catch { /* ignore cache read error */ }
  }
  const pastPapersDir = path.join(LIBRARY_ROOT, 'Past Papers');
  let shaCacheDirty = false;

  // Find all local files that are missing on remote or differ in size or LFS SHA-256 OID
  const missingOrChanged = [];
  const byFolderCounts = {};

  for (const lf of localFiles) {
    const rf = remoteMap.get(lf.relPath);
    let cachedSha = '';
    let relFromPP = '';
    let st = null;
    if (lf.relPath.startsWith('Past Papers/')) {
      relFromPP = path.relative(pastPapersDir, lf.fullPath).replace(/\\/g, '/');
      st = fs.statSync(lf.fullPath);
      const cached = shaCacheFiles[relFromPP];
      if (cached && cached.size === st.size && Math.abs((cached.mtimeMs || 0) - st.mtimeMs) < 5 && cached.sha) {
        cachedSha = cached.sha;
      }
    }

    const needsUpload = !rf || rf.size !== lf.size || !rf.lfsOid || (cachedSha && rf.lfsOid !== cachedSha);
    if (needsUpload) {
      let oid = cachedSha;
      if (!oid) {
        const buf = fs.readFileSync(lf.fullPath);
        oid = crypto.createHash('sha256').update(buf).digest('hex');
        if (relFromPP && st) {
          shaCacheFiles[relFromPP] = { size: st.size, mtimeMs: st.mtimeMs, sha: oid };
          shaCacheDirty = true;
        }
      }
      missingOrChanged.push({
        ...lf,
        oid
      });
      const topFolder = lf.relPath.split('/').slice(0, 3).join('/');
      byFolderCounts[topFolder] = (byFolderCounts[topFolder] || 0) + 1;
    }
  }

  if (shaCacheDirty) {
    try {
      fs.mkdirSync(DATA_DIR, { recursive: true });
      shaCacheObj.files = shaCacheFiles;
      shaCacheObj.updatedAt = new Date().toISOString();
      fs.writeFileSync(SHA_CACHE_PATH, JSON.stringify(shaCacheObj));
    } catch { /* ignore */ }
  }

  missingOrChanged.sort((a, b) => a.relPath.localeCompare(b.relPath));

  // Collect quarantined/moved remote paths from mislabel_remediation_ledger.json to delete from HF
  const remotePathsToDelete = [];
  if (fs.existsSync(MISLABEL_LEDGER_PATH)) {
    try {
      const mLedger = JSON.parse(fs.readFileSync(MISLABEL_LEDGER_PATH, 'utf8'));
      for (const remRel of mLedger.removed_rel_paths || []) {
        if (remoteMap.has(remRel) && !fs.existsSync(path.join(LIBRARY_ROOT, remRel))) {
          remotePathsToDelete.push(remRel);
        }
      }
    } catch { /* ignore */ }
  }

  console.log(`Found ${missingOrChanged.length} local files missing or out-of-sync on Hugging Face (${remotePathsToDelete.length} stale remote paths to delete):`);
  for (const [folder, count] of Object.entries(byFolderCounts).sort((a, b) => b[1] - a[1])) {
    console.log(`  - ${folder}: ${count} missing/changed files`);
  }

  fs.mkdirSync(DATA_DIR, { recursive: true });
  const startedAtMs = Date.now();
  let uploadStartedAtMs = null;
  let committedFiles = 0;
  let lfsProcessedInCurrentBatch = 0;
  let bytesUploaded = 0;
  let lastStatusWrite = 0;

  const writeHfStatus = (phase, currentBatch, totalChunks) => {
    const elapsedSec = Math.max(1, (Date.now() - startedAtMs) / 1000);
    const uploadElapsedSec = uploadStartedAtMs ? Math.max(1, (Date.now() - uploadStartedAtMs) / 1000) : 1;
    const doneTotal = Math.min(missingOrChanged.length, committedFiles + lfsProcessedInCurrentBatch);
    const filesPerMin = Number(((doneTotal / elapsedSec) * 60).toFixed(1));
    const mbps = uploadStartedAtMs ? Number(((bytesUploaded * 8) / (1024 * 1024) / uploadElapsedSec).toFixed(2)) : 0;
    const remaining = Math.max(0, missingOrChanged.length - doneTotal);
    const etaMinutes = filesPerMin > 0 ? Number((remaining / filesPerMin).toFixed(1)) : null;
    try {
      fs.writeFileSync(HF_STATUS_PATH, JSON.stringify({
        phase,
        startedAt: new Date(startedAtMs).toISOString(),
        updatedAt: new Date().toISOString(),
        elapsedSec: Math.round(elapsedSec),
        totalLocalFiles: localFiles.length,
        totalMissingInitial: missingOrChanged.length,
        committedFiles,
        doneTotal,
        remaining,
        percent: missingOrChanged.length > 0 ? Number(((doneTotal / missingOrChanged.length) * 100).toFixed(2)) : 100,
        currentBatch,
        totalBatches: totalChunks,
        mbUploaded: Number((bytesUploaded / (1024 * 1024)).toFixed(2)),
        mbps,
        filesPerMin,
        etaMinutes
      }, null, 2));
    } catch { /* ignore */ }
  };

  if (missingOrChanged.length === 0 && remotePathsToDelete.length === 0) {
    writeHfStatus('done', 0, 0);
    console.log(`\nAll ${localFiles.length.toLocaleString()} files are already 100% in sync on Hugging Face!`);
    return;
  }

  // Upload & commit in chunks of 2,000 files (~5 commits for 10k files via Xet CAS)
  const COMMIT_CHUNK_SIZE = 2000;
  const totalChunks = Math.ceil(missingOrChanged.length / COMMIT_CHUNK_SIZE);
  if (totalChunks > 0) {
    writeHfStatus('uploading', 1, totalChunks);
  }

  for (let c = 0; c < totalChunks; c++) {
    const chunk = missingOrChanged.slice(c * COMMIT_CHUNK_SIZE, (c + 1) * COMMIT_CHUNK_SIZE);
    lfsProcessedInCurrentBatch = 0;
    console.log(`\n--- Processing Batch ${c + 1}/${totalChunks} (${chunk.length} files) ---`);
    await ensureXetObjectsUploaded(
      chunk,
      (countDelta, bytesDelta) => {
        lfsProcessedInCurrentBatch += countDelta;
        bytesUploaded += bytesDelta;
        const now = Date.now();
        if (now - lastStatusWrite >= 5000) {
          lastStatusWrite = now;
          writeHfStatus('uploading', c + 1, totalChunks);
        }
      },
      () => {
        if (!uploadStartedAtMs) uploadStartedAtMs = Date.now();
      }
    );
    await sendCommit(
      `Sync missing/cleaned library files batch ${c + 1}/${totalChunks} (${chunk.length} files)`,
      chunk.map(f => ({
        key: 'lfsFile',
        value: { path: f.relPath, algo: 'sha256', oid: f.oid, size: f.size }
      }))
    );
    committedFiles += chunk.length;
    lfsProcessedInCurrentBatch = 0;
    writeHfStatus('uploading', c + 1, totalChunks);
  }

  if (remotePathsToDelete.length > 0) {
    const DEL_CHUNK = 500;
    const delBatches = Math.ceil(remotePathsToDelete.length / DEL_CHUNK);
    for (let d = 0; d < delBatches; d++) {
      const delSlice = remotePathsToDelete.slice(d * DEL_CHUNK, (d + 1) * DEL_CHUNK);
      await sendCommit(
        `Remove quarantined/moved mislabelled files (${d + 1}/${delBatches}, ${delSlice.length} paths)`,
        delSlice.map(p => ({ key: 'deletedFile', value: { path: p } }))
      );
    }
  }

  writeHfStatus('done', totalChunks, totalChunks);

  console.log('\n=== Full 100% Hugging Face Sync Completed! ===');
}

main().catch(err => {
  console.error('SYNC ERROR:', err);
  process.exit(1);
});
