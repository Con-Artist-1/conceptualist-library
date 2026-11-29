# Conceptualist Systems Library - AI Assistant Guide

Welcome! If you are an AI assistant tasked with working on the curated document repository (`e:\The Library\Past Papers`, `e:\The Library\IAL Books`, `e:\The Library\IGCSE Books`, and `e:\The Library\Cambridge Books`), please read this document carefully before making any changes. This library powers the independent Conceptualist Systems web archive (`https://www.conceptualist.uk`) and Hugging Face dataset (`Diavlon/mcmaster-docs-library`).

---

## 1. Directory Structure

The library is an independent **strictly international exam-board** study archive indexing **Pearson Edexcel International** and **Cambridge International (CAIE)** resources containing **78,545 archived files** (**74,675 deduplicated unique documents**) across **169 international subjects**: **19 Edexcel IAL**, **43 Edexcel IGCSE** (`19,833` files / `15,963` unique, Jan 2003 – Jun 2026), **31 Cambridge AS & A Level**, **45 Cambridge IGCSE**, and **31 Cambridge O Level** (`58,712` files / `58,712` unique across all 107/107 international syllabuses, 2002 – May/June 2026). UK domestic boards (OCR, UK AQA, UK Edexcel GCE/GCSE, WJEC/Eduqas) are strictly excluded.

**Main Root Folders:**
1. **`Past Papers\IAL`**: Contains Edexcel International A-Level (IAL) and legacy GCE Maths papers across 19 subjects (strictly excludes UK GCE non-Math specs and pre-launch years).
2. **`Past Papers\IGCSE`**: Contains Edexcel International GCSE (9–1) Modular (`4W*`), Linear (`4*`), and Legacy (`4*0` / 4-digit) papers across 43 subjects (including `Sciences (Double Award)` `B`/`C`/`P` papers and merged `Bangla`/`Bengali`).
3. **`Past Papers\Cambridge`**: Contains strictly international Cambridge Assessment International Education (CAIE) papers isolated under `A-Level\`, `IGCSE\`, and `O-Level\` (`<Subject (4-digit Code)>\<Year>\<Feb-March|May-June|Oct-Nov>\<canonicalFilename>`), unifying 9–1 equivalents (`09xx`/`71xx`) onto canonical A\*–G syllabuses and archiving `qp`, `ms`, `gt`, `er`, `in`, `ci`, `sf`, and `tn` files.
4. **`IAL Books`**: Contains Edexcel IAL student textbooks, lab books, and solution banks sorted by subject (`60` files).
5. **`IGCSE Books`**: Contains Edexcel IGCSE (9–1) student textbooks sorted by subject (`13` files).
6. **`Cambridge Books`**: Contains verified, `qpdf`-linearized Cambridge International coursebooks, textbooks, workbooks, laboratory practical books, revision guides, and answer booklets sorted under `A-Level`, `IGCSE`, and `O-Level` (`81` files across `32` syllabuses; `154` total books across both boards).

**Typical Hierarchy:**
- `Past Papers \ IAL \ <Subject> \ <Unit or Year> \ <Session> \ <File.pdf>`
- `Past Papers \ IGCSE \ <Subject> \ <Year> \ <Session> \ <File.pdf>`
- `Past Papers \ Cambridge \ <A-Level|IGCSE|O-Level> \ <Subject (Code)> \ <Year> \ <Feb-March|May-June|Oct-Nov> \ <Code_SeriesYY_Type[_Comp].pdf>`
- `IAL Books \ <Subject> \ <Book.pdf>`
- `IGCSE Books \ <Subject> \ <Book.pdf>`
- `Cambridge Books \ <A-Level|IGCSE|O-Level> \ <Subject (Code)> \ <Book.pdf>`

---

## 2. File Naming & Normalization Conventions

The naming conventions depend on the source batch:

- **Canonical Edexcel Format**: `[Subject]_[UnitCode]_[Year]-[Session]_[DocType].pdf` (e.g., `Math_WMA11_2024-Jan_QP.pdf`, `Biology_U3_2022-Jan_QP.pdf`).
- **AutomatePapers Format**: Retains clean standard names inside `Year\Session` folders (e.g., `QP U1.pdf`, `MS U2.pdf`, `QP Paper1R.pdf`).
- **Search & Unit Normalization (`src/searchEngine.js`, `src/unitParser.js`)**: Indexes structured whole-token/phrase fields per sitting (`buildFileSearchData`, `finalizeUnifiedSearchData`) alongside canonical Math branch disambiguation (`pure mathematics 1..4` → `wma11..wma14`, `further pure 1..3` → `fp1..fp3`, `mechanics 1..3` → `m1..m3`, `statistics 1..3` → `s1..s3`, `decision 1` → `d1`, `core 1..4|12|34` → `c1..c4|c12|c34`), strict separation of IAL `u1..u6` from IGCSE `p1..p4`, legacy unit normalization (merging Physics `WPH07` into `Unit 3 (WPH13)`), cover-code patterns (`WMA11/01`, `4MA1/2HR`), bidirectional session aliases (`May`/`June`/`Summer`, `Oct`/`Nov`), typo suggestions (`Did you mean`), `"quoted phrases"`, `-exclusions`, and partial-match fallback.

**Critical Rule:** All raw scraper timestamp suffixes (e.g., `_1700000000.pdf`) have been strictly stripped from the repository. `generate-index.js` also excludes known third-party `toaz.info-*` watermark artifacts, and `sync-sources.js --apply` automatically runs `scripts/audit-batch.py` before indexing. **Whenever you drop or scrape a new source batch outside `sync-sources.js`, ALWAYS run `scripts/audit-batch.py --dir "<dump-dir>" --apply-clean` immediately before `generate-index.js` and `sync-hf.js` so watermarks and mislabelled PDFs are caught right away.**

---

## 3. Web Application, Route Sharding & Indexing

The front-end application (React 19 + Vite 8 + Vercel Web Analytics & Speed Insights + MongoDB endpoints `/api/views` & `/api/telemetry`) located at `e:\The Library\search-app` uses multi-stage static data loading:
- `public/meta.json`: High-speed compact metadata & wizard catalog (`~110 KB`, `compactTree` removed) for `0ms` initial UI hydration across all 169 subjects.
- `dist/shards/*.json`: **176 compact route shards** (covering all 62 Edexcel subjects, 107 Cambridge subjects, 4 branch-level IAL Mathematics shards, textbooks, data-files, and audio) loaded in parallel with `meta.json` on cold landing pages.
- `public/index.json` & `public/index-cambridge.json`: Compact `v: 2` string-interned tuple catalogs (`src/lib/indexSerializer.js`) loaded on demand / background upgrade, paired with private prefix-grouped `api/_allowlist.json` for serverless API validation and Hugging Face `live_index.json` & `live_index_cambridge.json` fallbacks.
- `public/subtitles/`: Sharded Tier 1 subtitle index (`manifest.json` with `995` keys + **9 lazy subject shards**: `ial-french.json`, `ial-german.json`, `ial-spanish.json`, `igcse-chinese.json`, `igcse-esl.json`, `igcse-french.json`, `igcse-german.json`, `igcse-spanish.json`, `igcse-swahili.json` totaling **368 unique SHA-256 tracks** covering **100% of all 273/273 Edexcel `AUD` resources** across IAL & IGCSE). `generate-index.js` reports combined coverage from `public/subtitles/manifest.json` plus legacy `public/audio-subtitles.json` / `.data/audio_subtitles.json`. Newly added or Cambridge audio packs fall back cleanly to Tier 2 MongoDB (`audio_subtitles`, 1,200-segment / 320 KB caps) caching and Tier 3 on-demand browser generation (`inferWhisperLanguage`).

**Core Production Scripts (`search-app/scripts/`):**
The scripts directory contains strictly **11 essential utilities** (9 Node JS scripts + 2 Python QA/cleaning scripts). Keep all temporary/verification scripts outside the repo (e.g. in AppData scratch directories).

1. **Rebuild Metadata, Search Indexes & Subtitle Sync (updates `public/meta.json`, partitioned `public/index*.json`, private `api/_allowlist.json`, root `live_index.json` & `live_index_cambridge.json`, and preserves/merges `public/audio-subtitles.json`):**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\generate-index.js`" 2>&1" | Write-Output
   ```
2. **Vite Production Build & SEO Pre-Render (`dist/`):**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\build.js`" 2>&1" | Write-Output
   ```
3. **SEO Sitemap, `/llms.txt`, Route Shards & Static HTML Pre-rendering (`817` indexable sitemap URLs with per-route `<lastmod>` dates excluding `< 3`-file thin `noindex` routes, `176` shards, `820` canonical HTML routes + `404.html` with `821/821` exact static-vs-JSON-LD FAQ parity, deduplicated sitting rows, semantic `<main>` body sections outside `<nav>`, and `1,339` permanent `308` redirects in `vercel.json` + private `api/_redirects.js` for single-pass `api/redirect.js` query consolidation; always invoke via `scripts/build.js` rather than standalone against an already-prerendered `dist/index.html`):**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\prerender-seo.js`" 2>&1" | Write-Output
   ```
4. **Push Web App to GitHub (`Con-Artist-1/conceptualist-library`) via REST API script** *(NEVER run CLI `git push`, which hangs on interactive credential prompts; always sync local `.git` afterwards via `git fetch origin` + `git reset --mixed origin/main`)*:
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\push-github.js`" `"<commit message>`" > %TEMP%\gh_push.txt 2>&1 & type %TEMP%\gh_push.txt"
   ```
5. **Deploy to Vercel Production (`https://www.conceptualist.uk`) & IndexNow Ping (mandatory production deploy step after pushing):**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\deploy-vercel.js`" > %TEMP%\vercel_deploy.txt 2>&1 & type %TEMP%\vercel_deploy.txt"
   ```
   *(Automatically verifies `https://www.conceptualist.uk/<INDEXNOW_KEY>.txt` once READY and submits all canonical `public/sitemap.xml` URLs to `api.indexnow.org`; supports `--indexnow-only` / `--skip-indexnow` and `npm run indexnow`. Always confirm `=== Production Deployment READY! ===`.)*
6. **Sync Library Files to Hugging Face (`Diavlon/mcmaster-docs-library`):**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\sync-hf.js`" 2>&1" | Write-Output
   ```
7. **Upload Live Indexes (`live_index.json` & `live_index_cambridge.json`) to Hugging Face:**
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\upload-live-index-hf.js`" 2>&1" | Write-Output
   ```
8. **Sync New Past Papers From Verified Upstream Sources (`scripts/sync-sources.js`):**
   - **Dry-run preview (fast filter for new sessions, e.g. `2026+`):**
     ```powershell
     $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\sync-sources.js`" --dry-run --since=2026 2>&1" | Write-Output
     ```
   - **Download, optimize (`>= 5 MB` `/ObjStm`), and re-index:**
     ```powershell
     $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\sync-sources.js`" --apply --since=2026 2>&1" | Write-Output
     ```
   - **Supported `--board=edexcel|cambridge` & `--sources=`:**
     - **Edexcel International (`--board=edexcel`):** `bsr` (`britishstudentroom.com/edexcel/` + `/past-papers/edexcel-*/` subpages for 64 public Google Drive roots), `dp` (`dynamicpapers.com` authenticated via `DP_PASSWORD` in `.env`), `igexams` (`igexams.com` Edexcel IGCSE/IAL + Drive folders), `ssc` (`smartstudycampus.com`), `pmt` (`physicsandmathstutor.com/past-papers/` Edexcel IAL/IGCSE across 20 hubs with strict international unit/spec mapping), `pl` (`paperlords.org` REST API via `PL_ANON_KEY` in `.env`), `elevare` (`elevareisonline.com/papers` Edexcel IAL/IGCSE Drive folders + curated `edexcel_ial.js`/`edexcel_igcse.js`), `beh` (`bestexamhelp.com/exam/edexcel-international-gcse/` & `edexcel-international-a-level/`), and `almr` (`alevelmathsrevision.com/edexcel-ial-past-papers/`).
     - **Cambridge International (`--board=cambridge`, optional `--syllabuses=9702,0625,...`):** `beh` (`bestexamhelp.com/exam/` across `cambridge-international-a-level`, `cambridge-igcse`, `cambridge-igcse-9-1`, and `cambridge-o-level`), `elevare` (`elevareisonline.com/papers` Cambridge Drive roots + curated `cambridge_ial.js`/`cambridge_igcse.js`), `bsr` (`britishstudentroom.com/cambridge/` + `/past-papers/cambridge-*/` subpages for 41 Google Drive roots), `pmt` (`physicsandmathstutor.com/past-papers/` across 18 CIE/CAIE subject hubs), `almr` (`alevelmathsrevision.com/cambridge-ial-exam-papers/` for `9709` Mathematics 2003–2025 with pre-2020 `S1`/`S2`/`M2` component mapping), `cie` (`cambridgeinternational.org/programmes-and-qualifications/` official public past-paper PDFs across 100 syllabuses), and `papa` (`pastpapers.papacambridge.com/papers/caie/` dynamic 305-syllabus landing-page & session discovery). Supports `--dump-json=<filepath>` for dry-run missing-paper manifest generation and `--from-json=<filepath>` for resumable pre-planned bulk execution. Note: `pastpapers.co/caie` and `pastpapersacademy.com/content/past-papers/papers-index.json` are Cloudflare Turnstile-gated (HTTP 403) and intentionally excluded.
   - **Built-in Safeguards:**
     - **Strict International-Only Board Isolation:** In `--board=edexcel` mode, blocks non-Edexcel exam boards (`AQA`, `OCR`, `CIE`, `Cambridge`, `WJEC`, `Eduqas`), `toaz.info` artifacts, non-IAL subjects (`IAL_LAUNCH_YEAR` whitelist), IGCSE/GCSE codes leaking into IAL (`4w?[a-z]{2}\d`, `1B/1C/1P/2BR/1H`), UK GCE (`6BI0x`, `6CH0x`, `6PH0x`, `6EC0x`, `66xx` non-Math, `C1–C4`, `8xx`/`9xx`), and excludes grade boundaries, grade characteristics, syllabuses, timetables, formula sheets, notes, and specimen/SAMs. In `--board=cambridge` mode, enforces the strict `CAMBRIDGE_SYLLABUSES` (`107` international syllabuses) whitelist while blocking UK domestic GCSE/GCE, Edexcel/AQA/OCR/WJEC leaks, and specimen/syllabus files, unifying 9–1 equivalents onto primary syllabuses and archiving `qp`, `ms`, `er`, `gt`, `in`, `ci`, `sf`, `tn`, and `pm`.
     - **PDF trailer validation, multi-source fallbacks & incremental SHA-256:** Verifies `%PDF-` header, closing `%%EOF` trailer (last 8 KB), and absence of trailing HTML before saving; enforces per-host concurrency semaphores; keeps per-dedup-key fallback URLs across sources if a primary download fails validation; caches `(size, mtimeMs, sha256)` in `.data/library_sha_cache.json` (git-excluded via `push-github.js`) to avoid re-hashing unchanged files, automatically falls back to `curl.exe` (`600s` timeout) when large MP3/Modified-paper ZIPs (`50–155 MB`) exceed `fetch` timeouts, copies shared cross-subject `Sciences (Double Award)` papers (`1B`/`1C`/`1P` matching local Bio/Chem/Phys SHA-256) directly from disk, prioritizes explicit Pearson filename codes (`_rms_`, `_pef_`, `_que_`) over misfiled Drive folders, packs new `>= 5 MB` PDFs lacking `/ObjStm` when `qpdf` (`--qpdf=<path>` or `PATH`) is available, and triggers `generate-index.js`.
9. **Incrementally Pre-Index New Listening Audio Subtitles (`scripts/index-audio-subtitles.js`):**
   - **Dry-run preview (shows only newly added un-indexed audio tracks; supports `--board=edexcel|cambridge|all` and `--syllabuses=...`):**
     ```powershell
     $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\index-audio-subtitles.js`" --dry-run 2>&1" | Write-Output
     ```
   - **Pre-index only newly added audio tracks into `public/subtitles/` (skips all already-indexed SHA-256 tracks; supports `--cpu-only`):**
     ```powershell
     $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" `"e:\The Library\search-app\scripts\index-audio-subtitles.js`" 2>&1" | Write-Output
     ```
   - Uses local Whisper binaries & models in git-ignored `search-app/.data/whisper/` (`cpu/whisper-cli.exe`, `vulkan/whisper-cli.exe`, `models/ggml-base-q5_1.bin`, `models/ggml-silero-v5.1.2.bin` — models auto-download if absent). Always run `generate-index.js` before (so new files are in `public/index.json`) and after (to verify `AUD` coverage), followed by `sync-hf.js` + `upload-live-index-hf.js` (if new media files were added) + `build.js` + `push-github.js` + `.git` sync + `deploy-vercel.js`.
10. **Mandatory Post-Scrape / Source-Dump Watermark & Mislabel Gate (`scripts/audit-batch.py`):**
   - Runs automatically at the end of `sync-sources.js --apply` (using crash-safe `.data/pending_audit.json` and dual-SHA `.data/cleaned_sha_ledger.json` dedup; bypass only with `--skip-audit`).
   - **MUST be run manually immediately after any external scrape dump or manual folder drop** before running `generate-index.js` or `sync-hf.js`:
     ```powershell
     uv run --python 3.12 --with pymupdf --with pikepdf --with rapidocr-onnxruntime --with pillow python "e:\The Library\search-app\scripts\audit-batch.py" --dir "<path-to-new-dump-or-folder>" --apply-clean
     ```
   - Automatically strips known aggregator watermarks & clickable redirect annotations in-place via `clean-watermarks.py`, enforces `/Linearized` + `/ObjStm` on `>= 5 MB` PDFs, and quarantines unknown third-party URLs/domains, custom tutor/Telegram stamps, non-benign OCG watermark layers, corrupt/0-page PDFs, and cover-vs-filename mislabelled papers into `e:\The Library\.quarantine\<YYYY-MM-DD>\`.
11. **5-Stage Lossless Watermark Cleaner (`scripts/clean-watermarks.py`):**
   - Removes third-party link annotations (including FPDF inline annotations), footer/header vector bands, branded form XObjects (`A-PDF`, `XtremePapers`, `ShawonNotes`), watermark metadata/OCGs, and scanned corner stamps (`RapidOCR`) with an atomic `>= 98.5%` exam-text retention guard and `.data/cleaned_sha_ledger.json` dual-SHA tracking (`--csv <audit.csv>` or `--dir <folder>`).

---

## 4. In-House WebPDF Progressive Canvas Engine

- **`PdfViewerPane.jsx`, `VirtualPdfPage.jsx`, `pdfRangeTransport.js`, & `pdfLayoutMath.js`**: The in-house WebPDF reading engine (`search-app/src/PdfViewerPane.jsx`, code-split via `React.lazy`, backed by `VirtualPdfPage.jsx`, `src/lib/pdfRangeTransport.js`, and `src/lib/pdfLayoutMath.js`) powered by locally bundled **Mozilla PDF.js `4.10.38`** (`public/pdfjs/pdf.min.mjs?v=4.10.38-cs2`, `pdf.worker.min.mjs?v=4.10.38-cs2` with O(1) flat `/Pages` lookup, and **168 self-hosted `.bcmap` CMap tables** in `public/pdfjs/cmaps/`):

- **Progressive Canvas Virtualization & Two-Pass Rendering:** Renders pages on demand using `IntersectionObserver` with strict **Page-1-first isolation** (adjacent pages `±2` wait until Page 1 paints), fast initial draft rendering followed by background idle HiDPI (`requestIdleCallback`, up to `2.5x`, clamped against mobile/desktop GPU canvas pixel caps) double-buffered canvas upgrades, 1-time transient render retry, instant distant-page `scrollToPage` (`> 4` pages skips intermediate canvas mounts), inner `clientWidth` Fit-Width sizing, adaptive zoomed DPR capping, and offscreen canvas memory release.
- **Large-PDF Parallel Head+EOF Streaming (`>= 5 MB` Papers, `>= 4 MB` Books):** `createLargePdfRangeTransport` (`src/lib/pdfRangeTransport.js` + `src/lib/pdfPrewarm.js`) maintains an async-teardown-guarded 3-slot `PDFWorker` pool, caches resolved Hugging Face CDN URLs (`8 min` TTL), pairs `512 KB–1 MB` head bootstraps with parallel 2-chunk EOF tail prefetches (`0` extra Wave-1 RTT), streams `256 KB–512 KB` chunks via a priority-partitioned LIFO concurrency-6 queue with strict byte-length validation, `12s–15s` timeouts + 3-attempt retries, transfer-safe `.slice()` copies across a 160-chunk session-wide LRU RAM cache (preventing `ArrayBuffer` detachment), automatic `<= 25 MB` direct-fetch fallback, and a unified `0%–100%` determinate progress bar across both streamed and `< 5 MB` prewarmed papers. All `140` book PDFs (`154` book resources including `14` `.zip` solution banks) and `100%` of `>= 5 MB` PDFs across Edexcel & Cambridge are linearized (`/Linearized` + `/ObjStm`).
- **Direct Download, Page Rotation & Unified Engine:** All PDF previews use WebPDF natively with `90°` page rotation, `autoFocus` control + `Swap Panes` in Split View, unified `0%–100%` determinate progress bars across all streamed and `< 5 MB` PDFs (plus a 2px toolbar jump-stream bar), and direct file downloads. All 14 IAL Maths Worked Solution `.zip` archives (`P1–P4`, `M1–M3`, `S1–S3`, `D1`, `FP1–FP3`) stream their Central Directory and clicked chapter/exercise PDFs on demand via HTTP `206` Range requests (`src/zipPdfExtractor.js`) right inside WebPDF, IT/CS archives (`DF`) render dedicated download resource cards, and playable `.mp3`/`.wav`/`.zip` listening tracks dock cleanly above `QP`/Split views.
- **Synchronized Subtitles (`CC`) & Interactive Transcripts:** `src/zipAudioExtractor.js` unpacks `.zip` / nested `.zip` listening archives in browser memory (`DecompressionStream`), and `src/audioSubtitles.js` resolves synced captions across Tier 1 sharded `public/subtitles/manifest.json` + 9 lazy subject shards (`368` unique tracks / **100% of all 273 Edexcel IAL & IGCSE audio resources**) -> Tier 2 MongoDB `audio_subtitles` (`/api/views?subtitles=...&alts=...`, 1,200-segment / 320 KB caps) -> Tier 3 opt-in **Generate AI Subtitles** (adaptive RMS VAD + `Xenova/whisper-tiny` WASM live streaming across 15+ exam languages, persisted to MongoDB), alongside a click-to-seek **Full Transcript** drawer (`position: relative` container-relative autoscroll).
- **Adding New Audio Archives Incrementally:** Drop new `.mp3`/`.zip` files or Transcript PDFs into `Past Papers/` and run `generate-index.js` -> `index-audio-subtitles.js` -> `generate-index.js` -> `build.js` -> `sync-hf.js` / `upload-live-index-hf.js` -> `push-github.js` -> `.git` sync -> `deploy-vercel.js`. Existing tracks in `public/subtitles/` are skipped automatically by SHA-256 without re-transcribing prior years, only new tracks are transcribed and merged, and any un-indexed track stays transcribable on demand in browser.
- **Draggable Split Resizer & Navigation:** Desktop horizontal resizer + 2-Page Spread resizer (with optional solo **Cover** toggle, double-click 50/50 reset) + mobile touch resizer (`.modal-mobile-split-resizer`) inside `100dvh` modals — all with CSS `touch-action: none` and mouse-only `preventDefault()` guards to avoid React passive `touchstart` warnings; PDF.js `VerbosityLevel.ERRORS` keeps worker logs clean; focal-line scroll tracking decoupled from typing in the page box; scoped Split View keyboard shortcuts (`ArrowLeft`/`ArrowRight`, `PageUp`/`PageDown`, `Home`/`End`, Zoom `+`/`−`); cursor-anchored `Ctrl + Wheel` zoom.
- **WebPDF Non-Regression Guardrails (DO NOT OVERWRITE):**
  - **Custom Patched PDF.js Worker (`?v=4.10.38-cs2`):** `public/pdfjs/pdf.worker.min.mjs` includes a custom `Catalog.getPageDict` O(1) leaf lookup (`!a._hasNestedKids && C === h.length && h.length > 4`) and a `toplevelPagesDict` streaming guard (`!this.pdfManager.streamManager || this.pdfManager.streamManager.stream.isDataLoaded`). **Do not** blindly overwrite `public/pdfjs/` from upstream without re-applying these patches. Keep internal `apiVersion` as `"4.10.38"` and bump only `PDFJS_ASSET_VERSION` in `src/lib/pdfPrewarm.js` for cache busting.
  - **Transfer-Safe `.slice()` Ownership:** Every `Uint8Array` passed into or out of `sessionInitialCache`, `sessionChunkCache`, `assembleRangeFromParts`, `onDataRange`, `pdfPrewarm.js` (`isLiveUint8Array`, `cloneUint8Array`, `consumePrewarmedPdfBytes`, `consumePrewarmedRangeBootstrap`), and `PdfViewerPane.jsx` (`rawBytes.slice()`, `pdfData.slice()`) MUST be cloned via `.slice()` before `postMessage` transfer to prevent `ArrayBuffer` detachment crashes.
  - **Strict `206` Byte Validation & Teardown:** `createLargePdfRangeTransport` enforces exact HTTP `206` byte counts (`filled < expectedTotal` throws instead of caching partial chunks), `12s–15s` timeouts + 3-attempt backoff retries, `res.url` CDN persistence, and `<= 25 MB` direct-fetch fallback. `releasePdfWorker` awaits `Promise.allSettled([loadingTask.destroy(), loadedDoc.destroy()])` (`1500ms` timeout/discard), `titleRef` keeps `title` out of `loadDocument` deps, `initialDataPromise.catch(() => {})` prevents unhandled rejections, `VirtualPdfPage.jsx` clamps canvas dimensions (`4096px`/`12.5M` mobile, `6144px`/`25.1M` desktop) with 1-time `250ms` retry, and all loading states use the determinate `0%–100%` `role="progressbar"` + `.pdf-toolbar-stream-bar` + `.modal-action-link` controls.

---

## 5. Three-Theme System, Layout & S-Curve Motion Architecture

The platform supports **three academic themes** built cleanly with **semantic CSS custom properties** across `src/index.css`, `src/styles/welcome.css`, `src/styles/filter-drawer.css`, `src/styles/secondary.css`, and `src/styles/modal.css` (`:root, [data-theme='light']`, `[data-theme='dark']`, `[data-theme='oled']`, with WCAG AA Dark/OLED MS `#856314` `5.54:1` surfaces): **Academic Light** (`light`), **Academic Dark** (`dark`), and **Pure OLED** (`oled`). First-time un-cached visitors automatically follow the device's `prefers-color-scheme` (`dark` or `light`, including live OS changes) without writing `cs_theme`; clicking the theme toggle explicitly caches `'light' | 'dark' | 'oled'` across `localStorage ('cs_theme')` and a 1-year `cs_theme` cookie (`SameSite=Lax`, appending `; Secure` on HTTPS):

- **Anti-FOUC Critical Inline CSS & Strict SHA-256 CSP:** `<html lang="en-GB">` with static inline synchronous `<script>` (reading `<meta name="cs-boot">` and hashed by strict `script-src 'sha256-...'` in `vercel.json` — recompute hash whenever the inline `<head>` script changes) adds `html.js-enabled` and reads `cs_theme` (or falls back to `(prefers-color-scheme: dark)`) before first paint (`#meta-theme-color` + `data-theme`), while CSS sets `[data-theme='light']` (`#F4F3EF` / `#FFFFFF`), `[data-theme='dark']` (`#121417` / `#1B1E23`), and `[data-theme='oled']` (`#000000` / `#000000`) plus `@media (prefers-color-scheme: dark)` on `:root:not([data-theme])` and hides `html.js-enabled .seo-prerender-shell { display: none !important; }` (0ms pure-HTML reload flash for JS browsers while leaving `.seo-prerender-shell` visible for non-JS search and AI crawlers). Do not preload `/meta.json` or `roboto-mono-latin.woff2` in `index.html`.
- **Viewport Budget & Decluttered Chrome:** Header and search bar stay compact, `.footer-bottom` remains in normal document flow on desktop (never `fixed`/`sticky` at the bottom, preserving space on `1366x768` laptops), catalog filters collapse behind `.filter-drawer-toggle` (`#catalog-filter-drawer`), Home highlights **Past Papers** (`<a href="/papers">`), **Textbooks**, and **Listening Audio & Subtitles** (`Try Sample Track + CC` + `/audio`), and semantic `<a>` tags preserve `popstate` Back/Forward history.
- **Desktop Clarity & Zero-Emoji Rule:** Desktop action pills show clean human labels (`Question Paper`, `Mark Scheme`, `Examiner Report`, `Audio` — no redundant `(AUD)` suffixes) via `.btn-desktop-text`, keeping short tags (`QP`, `MS`, `ER`, `AUD`) on mobile (`<= 768px`) via `.btn-mobile-text`. Mobile renders a `3 x 3` footer button grid and keeps inputs `>= 16px` against iOS Safari zoom. Never use emojis in UI controls.
- **Directional View Transitions & S-Curve Motion (`App.jsx` & `index.css`):**
  - `toggleTheme` runs `document.startViewTransition(() => flushSync(...))` (canceling rapid overlapping clicks with `skipTransition()`), scopes `view-transition-name` strictly under `html.theme-vt` (`theme-header`, `theme-footer`, or `theme-modal-header`), and sets `mix-blend-mode: normal` on old/new snapshots.
  - Directional **S-curve wipes (`260ms cubic-bezier(0.72, 0, 0.28, 1)`)** gently start, sweep rapidly through the middle, and settle slowly: vertical top-to-bottom (`themeWipeTopToBottom`) on `::view-transition-new(root)` and horizontal left-to-right (`themeWipeLeftToRight`) on `theme-header`, `theme-footer`, and `theme-modal-header`.
  - GPU-only entrances (`uiEnterUp`, `uiRevealDown`, `modalBackdropIn`, `modalContainerIn`, `.pillar-card` hover at `135ms–175ms cubic-bezier(0.65, 0, 0.35, 1)`) and `:active { transform: scale(0.975); }` run **without** permanent `forwards`/`both` transform fill modes so WebPDF containers return cleanly to `transform: none`.
  - `html.modal-open` hides covered background panes (`visibility: hidden; pointer-events: none`), `.pdf-canvas` keeps hue-preserving dark/OLED filters with `will-change: filter;`, and `@media (prefers-reduced-motion: reduce)` bypasses `theme-vt` and clamps animations/transitions (including `::view-transition-*`) to `0.01ms`.

---

## 6. Environment Management

All deployment and sync credentials (`VERCEL_TOKEN`, `HF_TOKEN`, `GITHUB_TOKEN`, `GITHUB_REPO`, `INDEXNOW_KEY` matching the `public/<INDEXNOW_KEY>.txt` verification file, plus optional `MONGODB_URI`, `DP_PASSWORD`, and `PL_ANON_KEY`) are stored locally in git-ignored `e:\The Library\search-app\.env` (never accepted via CLI `process.argv`). Keep encrypted backups outside the repository.

---

## 7. Team & Credits

Core Conceptualist Systems contributors listed on `/about`:
- **Nafiz.R** — Co-Founder & Lead Architect
- **Nazmul.K** — Co-Founder & Systems Lead
- **Jemison Flaren** — Systems Architect
- **Gemin Arghen** — Infrastructure Engineer
- **Claudis Oppen** — Research & Intelligence Lead
- **Gemin Fauré Hidrojen** — Intern, Optimizer

---

## 8. Rules for Modifying this Library & App

1. **Do not break folder structures.** Stick to `Past Papers\IAL`, `Past Papers\IGCSE`, `Past Papers\Cambridge\{A-Level,IGCSE,O-Level}`, `IAL Books`, `IGCSE Books`, and `Cambridge Books`.
2. **Independent Archive & Non-Affiliation Copy.** NEVER claim the site, papers, or books are "Official Pearson", "Official Edexcel", or "Official Cambridge" in UI headings, badges, SEO titles/descriptions, JSON-LD, or docs. Keep the **Not affiliated with Pearson plc, Edexcel, or Cambridge University Press & Assessment** disclaimer intact on Home, Footer, and `/about`.
3. **Clean file names, Watermark/Mislabel Gate & Large-PDF `/ObjStm` prep.** Strip junk suffixes (`_1700000000.pdf`, aggregator prefixes) before indexing. Immediately run `scripts/audit-batch.py --dir "<new-dump>" --apply-clean` after any new scrape or source dump (automatic in `sync-sources.js --apply`) so watermarks are stripped, mislabelled/corrupt files are quarantined, and all `.pdf` files are verified valid PDFs (`%PDF-` header + `%%EOF` trailer + zero trailing HTML). Keep 100% of textbooks and `>= 5 MB` PDFs linearized with `qpdf --linearize --object-streams=generate` / `pikepdf` before `generate-index.js`, `sync-hf.js`, and `upload-live-index-hf.js`.
4. **Strict script hygiene.** Keep no scripts at repo root and strictly retain only the 11 core scripts in `search-app/scripts/` (`build.js`, `deploy-vercel.js`, `generate-index.js`, `index-audio-subtitles.js`, `prerender-seo.js`, `push-github.js`, `sync-hf.js`, `sync-sources.js`, `upload-live-index-hf.js`, `audit-batch.py`, `clean-watermarks.py`). Store temporary/verification scripts outside the repo (AppData scratch folder).
5. **Use Forward Slashes (`/`) in JSON.** Windows backslashes break static builds and Hugging Face URL resolution.
6. **Node Invocations:** Invoke Node scripts on Windows via Antigravity IDE's Electron runtime, piping `cmd /c "... 2>&1" | Write-Output` from PowerShell so GUI-subsystem stdout/stderr is captured cleanly:
   ```powershell
   $env:ELECTRON_RUN_AS_NODE="1"; cmd /c "`"C:\Users\Diavlon\AppData\Local\Programs\Antigravity IDE\Antigravity IDE.exe`" <script.js> 2>&1" | Write-Output
   ```
7. **Lint & Headless Testing:** Pass `oxlint src api scripts` (`0` warnings/errors with `"no-undef": "error"` in `.oxlintrc.json`) and test desktop (`1366x768`, `1440x900`) & mobile (`390x844`) views in Brave Origin Headless CDP (`--headless=new`, `--user-data-dir=<temp>`, navigate past initial `chrome://brave-origin-startup/` via `Page.navigate`) across Light, Dark, Pure OLED, Board Switcher (`/`, `/cambridge`) Back/Forward history, and both `prefers-reduced-motion: no-preference` and `reduce` via CDP before shipping. Verify `.data/audio_subtitles.json` is unpolluted by tests.
8. **Version & Changelog Discipline:** Increment `APP_VERSION` (`v8.4.2` for current release in `search-app/src/lib/appMeta.js`; Vite automatically stamps `__CS_APP_VERSION__` in `index.html`) and keep `CHANGELOG_HISTORY` in `search-app/src/data/changelogHistory.js` human, brief, and concise with fixed release timestamps when shipping features.
9. **Mandatory Release, Local Git Sync & Production Deploy Order:**
   - **Push:** Always run `scripts/push-github.js "<commit message>"` (NEVER run CLI `git push`, which hangs on interactive credential prompts).
   - **Sync Local `.git`:** Immediately run `git fetch origin` followed by `git reset --mixed origin/main` using GitHub Desktop's bundled `git.exe` (`$env:LOCALAPPDATA\GitHubDesktop\app-*\resources\app\git\cmd\git.exe` with `$env:GIT_TERMINAL_PROMPT="0"`) so local `main` stays synced to `origin/main`.
   - **Deploy & IndexNow:** Always run `scripts/deploy-vercel.js`, wait for `=== Production Deployment READY! ===` + `[IndexNow] Submitted ... canonical URLs`, and verify live deployment on `https://www.conceptualist.uk`.
10. **WebPDF Non-Regression Guardrails (DO NOT OVERWRITE):**
   - Never replace `public/pdfjs/pdf.worker.min.mjs` (`?v=4.10.38-cs2`) without preserving its O(1) flat `/Pages` lookup and `toplevelPagesDict` streaming guard, and never change PDF.js internal `apiVersion` (`"4.10.38"`; bump only `PDFJS_ASSET_VERSION` in `src/lib/pdfPrewarm.js`).
   - Never remove `.slice()` buffer isolation in `pdfRangeTransport.js`, `pdfPrewarm.js`, or `PdfViewerPane.jsx`, strict HTTP `206` byte-length validation, async `releasePdfWorker` teardown, `titleRef` decoupling, `VirtualPdfPage.jsx` canvas pixel/area clamping, or the unified `0%–100%` determinate `role="progressbar"` and `.pdf-toolbar-stream-bar`.
11. **SEO & Answer-Engine Non-Regression Guardrails (DO NOT OVERWRITE):**
   - **Edge `308` Query Consolidation:** Keep the 4 `?paper=`/`?year=`/`?variant=`/`?type=` rules in `vercel.json` `redirects` (NEVER `rewrites`), keep `api/redirect.js` + auto-generated private `api/_redirects.js` (`1,335` aliases, underscore-prefixed so Vercel returns `404` on `/api/_redirects`), keep `X-Robots-Tag: noindex, follow` on `?q=`, and keep `#paper=...&view=...` hash links (`useHashForPaper: true`).
   - **Exact `FAQPage` ↔ Visible DOM Parity (`821 / 821`):** Always pass `scopeAllBoards`, `searchQuery`, and `notFound` identically across `prerender-seo.js`, `seoRoutes.js`, `useSeoHeadSync.js`, and `archiveContext.js` -> `buildRouteFaqEntries` (`0` FAQs on unit pages, `404.html`, and `?q=`; visible FAQs on `/`, `/cambridge`, `/papers`, `/cambridge/papers`, `/textbooks*`, `/audio`, `/data-files`, curriculum hubs, and subject hubs).
   - **Thin `noindex` & Title/H1 Discipline:** Never emit `<link rel="canonical">`, sitemap URLs, `ItemList` entries, or dofollow UI links for `< 3`-file thin `noindex` units (`isThinUnitRoute`, `consolidatingCanonical: false`). Keep all `820` `<title>` tags `<= 56` chars with `0` duplicates, board name + human subject name preserved (never regress to code-only `CAIE <4-digit>` titles), concise em-dash-free H1s, and `ARCHIVE_FALLBACK_COUNTS` unified in `curriculumCatalog.js`.
   - **Semantic Body Links, Deduped Sittings & Clean Rebuilds:** Never nest prerender `<section>` blocks inside `<nav aria-label="Archive Navigation">`, keep `.archive-context-links` as `<div role="group">` (not `<nav>`), keep `groupSubjectSittingsForHtml` + `Set` deduplication (`0` duplicate sitting `<li>` rows), maintain `>= 3` body-only contextual inbound links across all `817` canonical routes in both static HTML and hydrated React, keep `/cambridge/papers` & `/textbooks/edexcel` + singular/plural grammar in `public/llms.txt`, and always rebuild via `scripts/build.js` (never standalone `prerender-seo.js` against an already-prerendered `dist/index.html`).

Enjoy working with this independent 78,545-file (74,675-unique-record) international Edexcel & Cambridge study archive!
