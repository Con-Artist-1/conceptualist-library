import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

import pikepdf
import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

SCRIPT_DIR = Path(__file__).resolve().parent
APP_DIR = SCRIPT_DIR.parent
LIBRARY_ROOT = APP_DIR.parent
PAST_PAPERS = LIBRARY_ROOT / "Past Papers"
DATA_DIR = APP_DIR / ".data"
LEDGER_PATH = DATA_DIR / "cleaned_sha_ledger.json"
BACKUP_ROOT = LIBRARY_ROOT / ".watermark_backup_2026-11-29"
DEFAULT_CSV = Path(
    r"C:\Users\Diavlon\.gemini\antigravity\brain\15e63fee-86c5-4f02-aa17-a9a701507ebd\scratch\watermarked_papers_v2.csv"
)

WM_RE = re.compile(
    r"bestexamhelp|dynamicpapers|xtremepapers|studentbounty|papacambridge|gceguide|savemyexams|"
    r"physicsandmathstutor|pmt\.education|^\s*PMT\s*$|exam-?mate|paperlords|britishstudentroom|"
    r"theallpapers|shawonnotes|igexams|students-resource|mymathscloud|pseudocode\.pro|"
    r"american\s+international\s+tutorial|mohammad\s+abdullah\s+al\s+mamun|t\.me/[a-zA-Z0-9_]{3,}|"
    r"downloaded\s+from\s+(?:https?://|www\.|papacambridge|[a-z0-9-]+\.(?:com|org|net))|"
    r"licensed\s+for\s+hosting[^\n]*only\.?|"
    r"re-uploading,\s*mirroring[^\n]*traceable\.?|"
    r"trace\s+id:\s*pc-[a-z0-9]+|"
    r"\d{4}(?:/\d{1,2})?\s+(?:question\s+paper|mark\s+scheme|insert|examiner\s+report|grade\s+thresholds|confidential\s+instructions|specimen\s+paper|(?:audio\s+|listening\s+)?transcript|role\s*play(?:\s+cards?)?|teachers?['’]?\s*notes)[^\n]*|"
    r"^\s*DFD\s*$",
    re.I | re.M,
)

WM_SPAN_RE = re.compile(
    r"bestexamhelp|dynamicpapers|xtremepapers|studentbounty|papacambridge|gceguide|savemyexams|"
    r"physicsandmathstutor|pmt\.education|^PMT$|exam-?mate|paperlords|britishstudentroom|"
    r"theallpapers|shawonnotes|igexams|students-resource|mymathscloud|pseudocode\.pro|"
    r"american\s+international\s+tutorial|mohammad\s+abdullah\s+al\s+mamun|t\.me/[a-zA-Z0-9_]{3,}|"
    r"downloaded\s+from\s+(?:https?://|papacambridge)|"
    r"licensed\s+for\s+hosting|re-uploading,\s*mirroring|trace\s+id:\s*pc-[a-z0-9]+|^DFD$",
    re.I,
)

CITATION_GUARD_RE = re.compile(
    r"\b(?:source\s*:|adapted\s+from|courtesy\s+of|taken\s+from|reproduced\s+from|extract\s+from)\b|"
    r"figure\s+\d+.*adapted\s+from",
    re.I,
)
NEVER_GUARD_BRANDS_RE = re.compile(
    r"papacambridge|bestexamhelp|dynamicpapers|xtremepapers|studentbounty|gceguide",
    re.I,
)


def is_guarded_citation(txt: str) -> bool:
    return bool(CITATION_GUARD_RE.search(txt)) and not bool(NEVER_GUARD_BRANDS_RE.search(txt))

OFFICIAL_DOMAINS = (
    "cambridgeinternational.org",
    "cambridge.org",
    "cie.org.uk",
    "ucles.org.uk",
    "ocr.org.uk",
    "pearson.com",
    "edexcel.com",
    "edexcel.org.uk",
    "btec.co.uk",
    "qualifications.pearson.com",
    "internationaleducation.discourse.group",
    "schoolsupporthub.cambridge.org",
    "w3.org",
    "adobe.com",
    "microsoft.com",
    "creativecommons.org",
    "gov.uk",
    "ofqual.gov.uk",
)

STREAM_WM_BYTES = [
    b"bestexamhelp", b"dynamicpapers", b"xtremepapers", b"studentbounty",
    b"papacambridge", b"gceguide", b"savemyexams", b"britishstudentroom",
    b"theallpapers", b"shawonnotes", b"igexams", b"students-resource",
    b"mymathscloud", b"pseudocode.pro", b"t.me/", b"mamun",
    b"american international tutorial", b"physicsandmathstutor",
]

SW_META_RE = re.compile(r"a-pdf\s*watermark|ilovepdf|fpdf", re.I)
URL_STRIP_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)

_WORKER_OCR = None


def get_ocr_engine():
    global _WORKER_OCR
    if _WORKER_OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _WORKER_OCR = RapidOCR()
    return _WORKER_OCR


def is_official_url(u: str) -> bool:
    low = u.lower()
    return any(od in low for od in OFFICIAL_DOMAINS)


def rect_iou_or_contained(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    inter = a & b
    if inter.is_empty:
        return 0.0
    ia = inter.get_area()
    aa = a.get_area()
    ba = b.get_area()
    if aa <= 0 or ba <= 0:
        return 0.0
    iou = ia / (aa + ba - ia)
    contained = ia / min(aa, ba)
    return max(iou, contained if min(aa, ba) / max(aa, ba) >= 0.4 else 0.0)


def extract_body_words(doc: pymupdf.Document) -> Counter:
    words = Counter()
    for page in doc:
        t = page.get_text("text", flags=0) or ""
        t = URL_STRIP_RE.sub(" ", t)
        t = WM_RE.sub(" ", t)
        words.update(re.findall(r"\w+", t))
    return words


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def clean_single_file(
    full_path: str | Path,
    rel_path: str,
    raw_bytes: bytes | None = None,
    backup_root: Path | None = BACKUP_ROOT,
) -> dict:
    p = Path(full_path)
    rel_slash = rel_path.replace("\\", "/")
    result = {
        "relPath": rel_slash,
        "status": "error",
        "reason": "",
        "shaRaw": "",
        "shaClean": "",
        "sizeBefore": 0,
        "sizeAfter": 0,
        "tiers": [],
    }

    try:
        if raw_bytes is None:
            raw_bytes = p.read_bytes()
        sz_before = len(raw_bytes)
        sha_before = sha256_bytes(raw_bytes)
        was_linearized = b"/Linearized" in raw_bytes[:1024]
        result["sizeBefore"] = sz_before
        result["shaRaw"] = sha_before
    except Exception as e:
        result["reason"] = f"read_error: {str(e)[:120]}"
        return result

    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception as e:
        result["reason"] = f"open_error: {str(e)[:120]}"
        return result

    tmp_path = p.with_name(p.name + f".clean.{os.getpid()}.tmp")
    try:
        n_before = len(doc)
        if n_before == 0:
            doc.close()
            result["reason"] = "zero_pages"
            return result

        words_before = extract_body_words(doc)
        tiers_used = set()

        ocgs = doc.get_ocgs() or {}
        fill_sign_ocgs = {
            xref for xref, info in ocgs.items()
            if "adobe fill" in (info.get("name") or "").lower()
        }

        # --- STAGE 1: Structural & Raster Overlay Removal ---
        blanked_xobjs = set()
        wm_xobj_names = set()

        for page in doc:
            page_links = list(page.get_links())
            non_off_links = [lk for lk in page_links if lk.get("uri") and not is_official_url(lk.get("uri"))]
            has_papa_link = any("papacambridge" in (lk.get("uri") or "").lower() for lk in non_off_links)

            for cxref in page.get_contents():
                try:
                    s = doc.xref_stream(cxref) or b""
                except Exception:
                    continue
                orig_s = s

                if re.search(rb"/QQAP(?:Im|GS)[0-9a-f]+", s, re.I):
                    doc.update_stream(cxref, b"")
                    tiers_used.add("S1:QQAPIm")
                    continue

                if has_papa_link and b"/TPL" in s and (b"/I1 Do" in s or b"0.9525" in s):
                    # Keep /TPL<k>'s original transform intact (avoids clipping landscape tables); strip only /I1 badge & pink box
                    s_papa = re.sub(rb"q\s+[\d.\s-]+cm\s+/I\d+\s+Do\s+Q", b"", s)
                    s_papa = re.sub(rb"q\s+1\.000\s+0\.753\s+0\.796\s+rg.*?ET\s+Q", b"", s_papa, flags=re.S)
                    if s_papa != s:
                        doc.update_stream(cxref, s_papa)
                        tiers_used.add("S1:PapaTPL")
                        continue

                if b"/Subtype /Watermark" in s or b"/Subtype/Watermark" in s:
                    def _strip_wm(m):
                        inner = m.group(1)
                        for nm in re.findall(rb"/([A-Za-z0-9_]+)\s+Do", inner):
                            wm_xobj_names.add(nm.decode("latin1", errors="ignore"))
                        return b""

                    s = re.sub(
                        rb"/Artifact\s*<<[^>]*?/Subtype\s*/Watermark[^>]*?>>\s*BDC(.*?)EMC",
                        _strip_wm,
                        s,
                        flags=re.S,
                    )
                    if s != orig_s:
                        doc.update_stream(cxref, s)
                        tiers_used.add("S1:WatermarkArtifact")

                if fill_sign_ocgs and b"/OC" in s and (b"Fill" in s or b"Fm" in s):
                    s2 = re.sub(rb"/OC\s+/MC\d+\s+BDC.*?EMC", b"", s, flags=re.S)
                    if s2 != s:
                        doc.update_stream(cxref, s2)
                        tiers_used.add("S1:OCG")

            for xo in page.get_xobjects():
                xref, xname = xo[0], xo[1]
                if xref in blanked_xobjs:
                    continue
                try:
                    s = doc.xref_stream(xref) or b""
                except Exception:
                    s = b""
                low_s = s.lower()
                is_wm_xo = any(k in low_s for k in STREAM_WM_BYTES)
                if not is_wm_xo and xname in wm_xobj_names:
                    is_wm_xo = True
                if not is_wm_xo and (xname.startswith("NxFm") or xname == "FormXob.pcm"):
                    is_wm_xo = True
                if not is_wm_xo and re.search(rb"\(PMT\)\s*Tj|\[.*PMT.*\]\s*TJ", s):
                    is_wm_xo = True
                if not is_wm_xo:
                    obj_str = doc.xref_object(xref, compressed=False)
                    if "/Private/Watermark" in obj_str or "/Private /Watermark" in obj_str:
                        is_wm_xo = True
                    elif fill_sign_ocgs:
                        if any(f"{ox} 0 R" in obj_str for ox in fill_sign_ocgs):
                            is_wm_xo = True
                        if b"mamun" in low_s or b"tutorial" in low_s or (b"1 1 1 rg" in low_s and len(s) < 600):
                            is_wm_xo = True
                if is_wm_xo:
                    doc.update_stream(xref, b"")
                    blanked_xobjs.add(xref)
                    tiers_used.add("S1:XObject")

        # --- STAGE 2: Streams, Link-Image IoU, URI Links, Metadata ---
        for page in doc:
            contents = page.get_contents()
            if len(contents) > 1:
                for cxref in contents:
                    try:
                        s = doc.xref_stream(cxref) or b""
                    except Exception:
                        s = b""
                    low_s = s.lower()
                    if len(s) <= 450 and any(k in low_s for k in STREAM_WM_BYTES):
                        doc.update_stream(cxref, b"")
                        tiers_used.add("S2:Stream")

            # Collect citation line rects on this page so we never delete official citation links
            citation_rects = []
            d_tmp = page.get_text("dict", flags=0)
            for blk in d_tmp.get("blocks", []):
                for ln in blk.get("lines", []):
                    ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
                    if is_guarded_citation(ltxt):
                        citation_rects.append(pymupdf.Rect(ln["bbox"]))

            def _is_guarded_link(lk_dict):
                lr = pymupdf.Rect(lk_dict["from"])
                return any(rect_iou_or_contained(lr, cr) >= 0.30 for cr in citation_rects)

            non_off_links = [
                lk for lk in page.get_links()
                if lk.get("uri") and not is_official_url(lk.get("uri")) and not _is_guarded_link(lk)
            ]
            if non_off_links:
                imgs = page.get_images(full=True)
                for lk in non_off_links:
                    lrect = pymupdf.Rect(lk["from"])
                    for im in imgs:
                        ixref = im[0]
                        for irect in page.get_image_rects(ixref):
                            if rect_iou_or_contained(lrect, irect) >= 0.70:
                                page.delete_image(ixref)
                                tiers_used.add("S2:LinkImageIoU")
                                break

            has_inline_wm_link = False
            for lk in list(page.get_links()):
                u = lk.get("uri")
                if u and not is_official_url(u) and not _is_guarded_link(lk):
                    if lk.get("xref", 0) > 0:
                        page.delete_link(lk)
                        tiers_used.add("S2:Link")
                    else:
                        has_inline_wm_link = True

            if has_inline_wm_link:
                ktype, kval = doc.xref_get_key(page.xref, "Annots")
                if ktype == "array":
                    remaining_entries = []
                    for m_ent in re.finditer(r"<<(?:<<.*?>>|[^<>])*>>|\d+\s+0\s+R", kval, re.S):
                        ent = m_ent.group(0)
                        u_m = re.search(r"/URI\s*\(([^)]+)\)", ent)
                        if u_m and not is_official_url(u_m.group(1)):
                            continue
                        remaining_entries.append(ent)
                    if remaining_entries:
                        doc.xref_set_key(page.xref, "Annots", "[" + " ".join(remaining_entries) + "]")
                    else:
                        doc.xref_set_key(page.xref, "Annots", "null")
                    tiers_used.add("S2:InlineAnnot")

        meta = dict(doc.metadata or {})
        meta_changed = False
        for k in ("producer", "creator", "author", "title", "subject", "keywords"):
            v = meta.get(k) or ""
            if v and (SW_META_RE.search(v) or WM_RE.search(v)):
                meta[k] = ""
                meta_changed = True
        if meta_changed:
            doc.set_metadata(meta)
            tiers_used.add("S2:Meta")

        # --- STAGE 3: Inline Text-Span Surgical Redaction ---
        for page in doc:
            d = page.get_text("dict", flags=0)
            redact_rects = []
            for blk in d.get("blocks", []):
                for ln in blk.get("lines", []):
                    ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
                    if is_guarded_citation(ltxt):
                        continue
                    for sp in ln.get("spans", []):
                        txt = (sp.get("text") or "").strip()
                        if txt and WM_SPAN_RE.search(txt) and not is_guarded_citation(txt):
                            r = pymupdf.Rect(sp["bbox"])
                            # Skip diagonal/rotated watermarks whose axis-aligned bbox spans >35x35pt over body tables
                            if r.width > 35 and r.height > 35:
                                continue
                            redact_rects.append(pymupdf.Rect(r.x0 - 0.5, r.y0 - 0.5, r.x1 + 0.5, r.y1 + 0.5))
            if redact_rects:
                for rr in redact_rects:
                    page.add_redact_annot(rr, fill=False)
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )
                tiers_used.add("S3:SpanRedact")

        # --- STAGE 4: OCR Corner Masking ONLY if Stages 1-3 did not already clean, on cover/p1/last at 110 DPI ---
        if not tiers_used:
            n_doc = len(doc)
            for pidx in sorted({0, min(1, n_doc - 1), n_doc - 1}):
                page = doc[pidx]
                txt = (page.get_text("text", flags=0) or "").strip()
                if len(txt) < 20 and len(page.get_images()) > 0:
                    from PIL import Image
                    import numpy as np

                    ocr_engine = get_ocr_engine()
                    pix = page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY)
                    img = Image.frombytes("L", [pix.width, pix.height], pix.samples)
                    res, _ = ocr_engine(np.array(img))
                    if res:
                        scale_x = page.rect.width / pix.width
                        scale_y = page.rect.height / pix.height
                        for item in res:
                            box, otxt = item[0], item[1]
                            if re.search(r"^\s*PMT\s*$|shawonnotes", otxt, re.I):
                                xs = [pt[0] * scale_x for pt in box]
                                ys = [pt[1] * scale_y for pt in box]
                                r = pymupdf.Rect(min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
                                if r.y1 < page.rect.height * 0.15 or r.y0 > page.rect.height * 0.85:
                                    page.draw_rect(r, color=(1, 1, 1), fill=(1, 1, 1))
                                    tiers_used.add("S4:OCRMask")

        if not tiers_used:
            doc.close()
            result["status"] = "skipped_noop"
            result["shaClean"] = sha_before
            result["sizeAfter"] = sz_before
            return result

        # --- STAGE 5: Compact Save in RAM + Linearize (>= 5 MB only) ---
        out_bytes = doc.tobytes(garbage=4, deflate=True, use_objstms=1)
        doc.close()

        if len(out_bytes) >= 5 * 1024 * 1024:
            lin_buf = io.BytesIO()
            with pikepdf.open(io.BytesIO(out_bytes)) as pdf:
                pdf.save(
                    lin_buf,
                    linearize=True,
                    object_stream_mode=pikepdf.ObjectStreamMode.generate,
                )
            out_bytes = lin_buf.getvalue()
            tiers_used.add("S5:Linearize")

        # --- ATOMIC VERIFICATION IN RAM BEFORE REPLACE ---
        vdoc = pymupdf.open(stream=out_bytes, filetype="pdf")
        n_after = len(vdoc)
        words_after = extract_body_words(vdoc)
        vdoc.close()

        if n_after != n_before or n_after == 0:
            raise RuntimeError(f"page_count_mismatch {n_before}->{n_after}")

        total_bw = sum(words_before.values())
        kept_bw = sum((words_before & words_after).values())
        lost_bw = total_bw - kept_bw
        pres = (100.0 * kept_bw / total_bw) if total_bw else 100.0

        if total_bw >= 100 and pres < 98.5:
            # Allow if OCR variance on image-only doc (Stage 4 or scanned)
            if total_bw > 0 and "S4:OCRMask" not in tiers_used:
                raise RuntimeError(f"text_loss_exceeded pres={pres:.2f}% ({lost_bw}/{total_bw} lost)")
        elif total_bw < 100 and lost_bw > 3 and "S4:OCRMask" not in tiers_used:
            raise RuntimeError(f"short_doc_text_loss lost={lost_bw}/{total_bw}")

        # Backup original & atomically replace
        if backup_root is not None:
            bkp = backup_root / rel_path
            if not bkp.exists():
                bkp.parent.mkdir(parents=True, exist_ok=True)
                bkp.write_bytes(raw_bytes)

        tmp_path.write_bytes(out_bytes)
        os.replace(tmp_path, p)
        result["status"] = "cleaned"
        result["shaClean"] = sha256_bytes(out_bytes)
        result["sizeAfter"] = len(out_bytes)
        result["tiers"] = sorted(tiers_used)
        return result

    except Exception as e:
        try:
            doc.close()
        except Exception:
            pass
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass
        result["status"] = "aborted"
        result["reason"] = str(e)[:180]
        return result


def init_worker():
    os.environ["OMP_NUM_THREADS"] = "1"
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)


def process_batch(batch):
    out = []
    for full_path, rel_path, raw_bytes in batch:
        out.append(clean_single_file(full_path, rel_path, raw_bytes=raw_bytes, backup_root=BACKUP_ROOT))
    return out


def load_ledger() -> dict:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"updatedAt": "", "entries": {}}


def save_ledger(ledger: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ledger["updatedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    tmp = LEDGER_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger), encoding="utf-8")
    os.replace(tmp, LEDGER_PATH)


def main():
    parser = argparse.ArgumentParser(description="5-Stage Lossless Watermark Cleaner")
    parser.add_argument("--csv", default=str(DEFAULT_CSV))
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    ledger = load_ledger()
    entries = ledger.setdefault("entries", {})

    rows = []
    with open(args.csv, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row["path"])
    if args.limit > 0:
        rows = rows[: args.limit]

    # Sort sequentially by path so HDD reads stay in directory order
    rows.sort()
    total = len(rows)
    print(f"Loaded {total} target PDFs. Existing ledger entries: {len(entries)}", flush=True)

    t0 = time.time()
    stats = Counter()
    aborted = []
    batch = []
    in_flight = set()
    processed = 0
    next_report = 1000
    next_flush = 500
    iso_now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    def handle_results(res_list):
        nonlocal processed, next_report, next_flush
        for r in res_list:
            processed += 1
            stats[r["status"]] += 1
            if r["status"] == "cleaned":
                entries[r["relPath"]] = {
                    "shaRaw": r["shaRaw"],
                    "shaClean": r["shaClean"],
                    "sizeBefore": r["sizeBefore"],
                    "sizeAfter": r["sizeAfter"],
                    "tiers": r["tiers"],
                    "cleanedAt": iso_now,
                }
            elif r["status"] == "aborted":
                aborted.append(r)

        if processed >= next_flush:
            save_ledger(ledger)
            while next_flush <= processed:
                next_flush += 500

        if processed >= next_report or processed == total:
            dt = time.time() - t0
            rate = processed / dt if dt > 0 else 0
            eta = (total - processed) / rate if rate > 0 else 0
            print(
                f"Progress: {processed}/{total} ({100*processed/total:.1f}%) | "
                f"cleaned={stats['cleaned']} skipped_noop={stats['skipped_noop']} "
                f"skipped_done={stats['skipped_done']} aborted={stats['aborted']} | "
                f"{rate:.1f} PDF/s | ETA {eta/60:.1f}m",
                flush=True,
            )
            while next_report <= processed:
                next_report += 1000

    with ProcessPoolExecutor(max_workers=3, initializer=init_worker) as ex:
        for rel in rows:
            rel_slash = rel.replace("\\", "/")
            full = PAST_PAPERS / rel
            if not full.exists():
                stats["missing"] += 1
                processed += 1
                continue

            # Fast resume check: skip if ledger sizeAfter matches disk (or shaClean when size unchanged)
            prev = entries.get(rel_slash)
            if prev:
                try:
                    cur_sz = full.stat().st_size
                    if cur_sz == prev.get("sizeAfter") and (
                        prev.get("sizeBefore") != prev.get("sizeAfter")
                        or sha256_file(full) == prev.get("shaClean")
                    ):
                        stats["skipped_done"] += 1
                        processed += 1
                        continue
                except Exception:
                    pass

            try:
                sz = full.stat().st_size
                raw_bytes = full.read_bytes() if sz <= 8 * 1024 * 1024 else None
                batch.append((str(full), rel, raw_bytes))
            except Exception as e:
                stats["read_error"] += 1
                aborted.append({"relPath": rel_slash, "status": "aborted", "reason": str(e)[:120]})
                processed += 1
                continue

            if len(batch) >= 25:
                in_flight.add(ex.submit(process_batch, batch))
                batch = []
                if len(in_flight) >= 6:
                    done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                    for fut in done:
                        handle_results(fut.result())

        if batch:
            in_flight.add(ex.submit(process_batch, batch))
        while in_flight:
            done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
            for fut in done:
                handle_results(fut.result())

    save_ledger(ledger)
    report = {
        "total": total,
        "elapsed_sec": round(time.time() - t0, 2),
        "stats": dict(stats),
        "aborted": aborted[:100],
        "aborted_total": len(aborted),
    }
    (DATA_DIR / "clean_watermarks_summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("CLEANING COMPLETE:", json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
