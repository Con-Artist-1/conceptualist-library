import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

SCRIPT_DIR = Path(__file__).resolve().parent
APP_DIR = SCRIPT_DIR.parent
LIBRARY_ROOT = APP_DIR.parent
PAST_PAPERS = LIBRARY_ROOT / "Past Papers"
DATA_DIR = APP_DIR / ".data"
SHA_CACHE_PATH = DATA_DIR / "library_sha_cache.json"
DEFAULT_QUARANTINE = LIBRARY_ROOT / ".quarantine"

# Load clean-watermarks.py dynamically (filename has a hyphen)
_spec = importlib.util.spec_from_file_location("clean_watermarks", SCRIPT_DIR / "clean-watermarks.py")
cw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cw)

URL_RE = re.compile(r"(?:https?://|www\.)[a-zA-Z0-9._-]+\.[a-zA-Z]{2,}(?:/[^\s<>)\]]*)?", re.I)
EXAM_URL_HINT_RE = re.compile(
    r"paper|exam|revision|study|notes|tutor|alevel|igcse|gcse|olevel|cambridge|edexcel|past|resource|academy|school|archive",
    re.I,
)
CUSTOM_STAMP_LINE_RE = re.compile(
    r"(?:@\w+|\+\d{2,3}[\s-]?\d{6,}|telegram|whatsapp|tutorial|coaching|compiled\s+by|prepared\s+by|scanned\s+by|courtesy\s+of)",
    re.I,
)
OFFICIAL_LINE_RE = re.compile(r"pearson|edexcel|cambridge|ucles|btec|register|copyright", re.I)
BENIGN_OCGS = {
    "Layer 1", "Guides and Grids", "Headers/Footers", "Marks and Bleeds", "Artwork",
    "Text layer", "Watermark", "OMR grids", "OMR grid guides", "HeaderFooter",
    "Background", "DRAFT", "Exemplar", "IRM",
}

TRADEMARK_STRIP_RE = re.compile(r"®?\s*IGCSE™?\s+is\s+(?:the|a)\s+registered\s+trademark[^\n]*", re.I)
CAM_FILE_RE = re.compile(r"^(\d{4})_([swm])(\d{2})_([a-z]{2})(?:_(\d{1,2}))?(?:\.pdf)?$", re.I)
EDEXCEL_UNIT_RE = re.compile(r"(?<![A-Z0-9])(W[A-Z]{2}\d{2}|4[A-Z]{2}\d|6\d{3})(?![A-Z0-9])", re.I)
PDF_CAM_CODE_RE = re.compile(r"\b(\d{4})/(\d{1,2})\b")
PDF_EDEXCEL_CODE_RE = re.compile(r"(?<![A-Z0-9])(W[A-Z]{2}\d{2}|4[A-Z]{2}[0-9O]|6\d{3})(?![A-Z0-9])", re.I)
SESSION_MAP_CAM = {"s": "May-Jun", "w": "Oct-Nov", "m": "Feb-Mar"}
HEADER_MONTH_YEAR_RE = re.compile(
    r"\b(January|February\s*/\s*March|February|March|May\s*/\s*June|May|June|Summer|October\s*/\s*November|October|November|Autumn)\s+(20[0-2]\d)\b",
    re.I,
)
COVER_DAY_DATE_RE = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+\d{1,2}\s+(January|February|March|April|May|June|July|October|November|December)\s+(20[0-2]\d)\b",
    re.I,
)
TWIN_SYLLABUS_PAIRS = {
    frozenset(("0475", "0486")), frozenset(("0475", "0992")), frozenset(("0654", "0973")),
    frozenset(("0410", "0978")), frozenset(("0580", "0980")), frozenset(("0620", "0971")),
    frozenset(("0625", "0972")), frozenset(("0610", "0970")), frozenset(("0478", "0984")),
    frozenset(("0452", "0985")), frozenset(("0450", "0986")), frozenset(("0455", "0987")),
    frozenset(("0460", "0976")), frozenset(("0470", "0977")), frozenset(("0500", "0990")),
    frozenset(("0510", "0993")), frozenset(("0511", "0991")), frozenset(("0520", "7156")),
    frozenset(("0525", "7159")), frozenset(("0530", "7160")), frozenset(("0653", "0973")),
    frozenset(("9698", "9990")), frozenset(("9608", "9618")),
}


def normalize_session(raw_sess: str) -> str:
    s = raw_sess.lower().replace(" ", "")
    if "jan" in s:
        return "Jan"
    if "feb" in s or "mar" in s:
        return "Feb-Mar"
    if "may" in s or "jun" in s or "summer" in s or "jul" in s:
        return "May-Jun"
    if "oct" in s or "nov" in s or "autumn" in s or "dec" in s:
        return "Oct-Nov"
    return ""


def normalize_domain(url_or_host: str) -> str:
    s = url_or_host.strip().lower()
    if not s.startswith(("http://", "https://")):
        s = "http://" + s
    try:
        host = urlparse(s).hostname or ""
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def is_covid_shift(ey, es, ay, as_):
    if ey == 2020 and ay == 2020 and {es, as_} == {"May-Jun", "Oct-Nov"}:
        return True
    if {(ey, es), (ay, as_)} in ({(2020, "Oct-Nov"), (2021, "Jan")}, {(2020, "May-Jun"), (2021, "Jan")}):
        return True
    return False


def check_pdf_for_gate(full_path: Path, rel_path: str) -> dict:
    """Inspect a PDF for corruption, mislabels, and known/unknown watermarks."""
    res = {"corrupt": None, "mislabeled": [], "watermarked": []}
    try:
        doc = pymupdf.open(str(full_path))
    except Exception as e:
        res["corrupt"] = f"open_error:{str(e)[:80]}"
        return res

    try:
        n = len(doc)
        if n == 0:
            doc.close()
            res["corrupt"] = "zero_pages"
            return res

        meta = doc.metadata or {}
        p0_text = doc[0].get_text("text", flags=0) or ""
        p1_text = (doc[1].get_text("text", flags=0) or "") if n > 1 else ""
        pmid_text = (doc[n // 2].get_text("text", flags=0) or "") if n > 3 else ""
        plast_text = (doc[n - 1].get_text("text", flags=0) or "") if n > 2 else ""
        combined = (p0_text + "\n" + p1_text + "\n" + pmid_text + "\n" + plast_text).strip()

        # OCR fallback for scanned image-only page 0
        if len(combined) < 20 and len(doc[0].get_images()) > 0:
            from PIL import Image
            import numpy as np

            ocr = cw.get_ocr_engine()
            pix = doc[0].get_pixmap(dpi=130, colorspace=pymupdf.csGRAY)
            img = Image.frombytes("L", [pix.width, pix.height], pix.samples)
            ocr_res, _ = ocr(np.array(img))
            if ocr_res:
                p0_text = "\n".join(it[1] for it in ocr_res if len(it) >= 2 and it[1])
                combined = p0_text

        # 1. Watermark & Tamper checks (known + unknown)
        ocgs = doc.get_ocgs() or {}
        for info in ocgs.values():
            nm = info.get("name") or ""
            if nm and nm not in BENIGN_OCGS:
                res["watermarked"].append(f"ocg:{nm}")

        sampled = sorted({0, min(1, n - 1), n // 2, n - 1})
        uri_links = []
        for idx in sampled:
            for lk in doc[idx].get_links():
                u = lk.get("uri")
                if u:
                    uri_links.append(u)
                    if not cw.is_official_url(u):
                        res["watermarked"].append(f"uri:{normalize_domain(u)}")

        if "please check the examination details below" in p0_text.lower() and not re.search(
            r"pearson\s+edexcel|edexcel", p0_text, re.I
        ):
            res["watermarked"].append("cover_tampered")

        for ln in combined.splitlines():
            if cw.WM_RE.search(ln) and not cw.CITATION_GUARD_RE.search(ln):
                res["watermarked"].append("brand_text")
                break

        prod_creat = f"{meta.get('producer') or ''} {meta.get('creator') or ''}"
        if cw.SW_META_RE.search(prod_creat):
            res["watermarked"].append("wm_software_meta")

        p0_hosts = {normalize_domain(u) for u in URL_RE.findall(p0_text)}
        other_hosts = {normalize_domain(u) for u in URL_RE.findall(p1_text + "\n" + plast_text)}
        for h in (p0_hosts & other_hosts):
            if h and not cw.is_official_url(h) and EXAM_URL_HINT_RE.search(h):
                res["watermarked"].append(f"repeated_url:{h}")

        if n >= 3:
            l0 = {ln.strip() for ln in p0_text.splitlines() if 4 <= len(ln.strip()) <= 120}
            l1 = {ln.strip() for ln in p1_text.splitlines() if 4 <= len(ln.strip()) <= 120}
            ll = {ln.strip() for ln in plast_text.splitlines() if 4 <= len(ln.strip()) <= 120}
            for ln in (l0 & l1 & ll):
                if CUSTOM_STAMP_LINE_RE.search(ln) and not OFFICIAL_LINE_RE.search(ln):
                    res["watermarked"].append("custom_repeated_stamp")
                    break

        doc.close()

        # 2. Mislabel checks (high-precision v2 rules)
        parts = rel_path.replace("/", os.sep).split(os.sep)
        board = parts[0] if parts else ""
        stem = Path(rel_path).stem
        parent = parts[-2] if len(parts) >= 2 else ""

        exp_dt = None
        m_cam = CAM_FILE_RE.match(Path(rel_path).name)
        exp_cam_syll = None
        exp_year = None
        exp_sess = None
        if m_cam:
            exp_cam_syll = m_cam.group(1)
            exp_sess = SESSION_MAP_CAM.get(m_cam.group(2).lower())
            exp_year = 2000 + int(m_cam.group(3))
            exp_dt = {"qp": "QP", "ms": "MS", "er": "ER", "in": "IN", "gt": "GT", "ci": "CI"}.get(m_cam.group(4).lower())

        if exp_year is None:
            for pt in parts:
                my = re.search(r"\b(20[0-2]\d)\b", pt)
                if my:
                    exp_year = int(my.group(1))
                    break
        if exp_sess is None:
            joined = " ".join(parts)
            if re.search(r"\bJan(?:uary)?\b", joined, re.I): exp_sess = "Jan"
            elif re.search(r"\b(?:Feb|Mar|March)\b", joined, re.I): exp_sess = "Feb-Mar"
            elif re.search(r"\b(?:May|Jun|June)\b", joined, re.I): exp_sess = "May-Jun"
            elif re.search(r"\b(?:Oct|Nov|November)\b", joined, re.I): exp_sess = "Oct-Nov"

        if exp_dt is None:
            lfn, lpar = stem.lower(), parent.lower()
            if re.search(r"(?:^|[_\s-])qp(?:[_\s-]|$)|question[-_\s]?paper|\bque\b", lfn) or "question-paper" in lpar: exp_dt = "QP"
            elif re.search(r"(?:^|[_\s-])ms(?:[_\s-]|$)|mark[-_\s]?scheme|\brms\b", lfn) or "mark-scheme" in lpar: exp_dt = "MS"
            elif re.search(r"(?:^|[_\s-])er(?:[_\s-]|$)|examiner[-_\s]?report|\bpef\b", lfn) or "examiner-report" in lpar: exp_dt = "ER"
            elif re.search(r"(?:^|[_\s-])in(?:[_\s-]|$)|\binsert\b", lfn) or "insert" in lpar: exp_dt = "IN"
            elif re.search(r"(?:^|[_\s-])(?:gt|gb)(?:[_\s-]|$)|grade[-_\s]?(?:thresholds|boundaries)", lfn): exp_dt = "GT"

        p0_clean = TRADEMARK_STRIP_RE.sub("", p0_text)
        p0_lines = [ln.strip() for ln in p0_clean.splitlines() if ln.strip()]
        head5 = "\n".join(p0_lines[:5])
        head15 = "\n".join(p0_lines[:15])
        p0_full = "\n".join(p0_lines)

        act_dt = None
        if re.search(r"location\s+entry\s+codes", head5, re.I) and n <= 2: act_dt = "LEC"
        elif re.search(r"grade\s+thresholds|grade\s+boundaries", head15, re.I): act_dt = "GT"
        elif re.search(r"principal\s+examiner(?:s['’]?)?\s+reports?\s+for\s+teachers|examiners['’]?\s*report|moderators['’]?\s*report|principal\s+examiner\s+feedback", head15, re.I): act_dt = "ER"
        elif re.search(r"\bmark\s+scheme\b", head15, re.I): act_dt = "MS"
        elif re.search(r"(?m)^(?:CONFIDENTIAL\s+INSTRUCTIONS|Confidential\s+Instructions)\b", p0_full): act_dt = "CI"
        elif (
            re.search(r"this\s+insert\s+contains|(?m)^(?:INSERT|READING\s+BOOKLET\s+INSERT|SOURCE\s+BOOKLET|RESOURCE\s+BOOKLET)\b", p0_full, re.I)
            and not re.search(r"additional\s+materials\s*:|question\s+paper", p0_full, re.I)
        ): act_dt = "IN"
        elif re.search(r"centre\s+number|candidate\s+number|candidate\s+surname|instructions\s+to\s+candidates|read\s+these\s+instructions\s+first", p0_full, re.I): act_dt = "QP"

        if exp_dt and act_dt and exp_dt != act_dt:
            res["mislabeled"].append(f"doc_type:expected={exp_dt},actual={act_dt}")

        if board == "Cambridge" and exp_cam_syll:
            cam_codes = PDF_CAM_CODE_RE.findall(p0_full + "\n" + p1_text)
            pdf_sylls = {c[0] for c in cam_codes}
            if pdf_sylls and exp_cam_syll not in pdf_sylls:
                if not any(frozenset((exp_cam_syll, a)) in TWIN_SYLLABUS_PAIRS for a in pdf_sylls):
                    res["mislabeled"].append(f"syllabus:expected={exp_cam_syll},actual={','.join(sorted(pdf_sylls))}")

        # Exam date check (only explicit cover/header lines; ignore accounting balance-sheet dates)
        pre_q = []
        for ln in p0_lines[:18]:
            if re.match(r"^(?:Question\s+1\b|1\s+[A-Z]|Section\s+A\b)", ln):
                break
            if re.search(r"\b(?:31\s+(?:March|December|January|May|June|October)|year\s+ended|ended\s+31)\b", ln, re.I):
                continue
            pre_q.append(ln)
        m_dt = COVER_DAY_DATE_RE.search("\n".join(pre_q)) or HEADER_MONTH_YEAR_RE.search("\n".join(pre_q))
        if m_dt and exp_year:
            act_sess = normalize_session(m_dt.group(1))
            act_year = int(m_dt.group(2))
            if act_year != exp_year and not is_covid_shift(exp_year, exp_sess, act_year, act_sess):
                res["mislabeled"].append(f"year:expected={exp_year},actual={act_year}")
            elif exp_sess and act_sess and act_sess != exp_sess and not is_covid_shift(exp_year, exp_sess, act_year, act_sess):
                res["mislabeled"].append(f"session:expected={exp_sess},actual={act_sess}")

    except Exception as e:
        try:
            doc.close()
        except Exception:
            pass
        res["corrupt"] = f"proc_error:{str(e)[:80]}"

    res["watermarked"] = sorted(set(res["watermarked"]))
    return res


def quarantine_file(src: Path, quarantine_root: Path, category: str, base_root: Path):
    day = datetime.date.today().isoformat()
    try:
        rel = src.relative_to(base_root)
    except ValueError:
        rel = Path(src.name)
    dest = quarantine_root / day / category / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    return str(dest)


def main():
    parser = argparse.ArgumentParser(description="Pre-index quality gate for newly scraped batches")
    parser.add_argument("--pending-json", default="")
    parser.add_argument("--dir", default="")
    parser.add_argument("--base-root", default=str(PAST_PAPERS))
    parser.add_argument("--quarantine-dir", default=str(DEFAULT_QUARANTINE))
    parser.add_argument("--apply-clean", action="store_true")
    args = parser.parse_args()

    base_root = Path(args.base_root)
    quarantine_root = Path(args.quarantine_dir)

    targets = []
    if args.pending_json and Path(args.pending_json).exists():
        data = json.loads(Path(args.pending_json).read_text(encoding="utf-8"))
        targets = [Path(p) for p in data.get("paths", []) if str(p).lower().endswith(".pdf")]
    elif args.dir and Path(args.dir).exists():
        for dp, _, fns in os.walk(args.dir):
            for fn in fns:
                if fn.lower().endswith(".pdf"):
                    targets.append(Path(dp) / fn)

    if not targets:
        print("[audit-batch] No pending PDFs to audit.")
        return

    ledger = cw.load_ledger()
    entries = ledger.setdefault("entries", {})

    summary = {"checked": 0, "clean": 0, "watermarked_cleaned": 0, "quarantined": [], "failed_clean_quarantined": []}

    for src in targets:
        if not src.exists():
            continue
        summary["checked"] += 1
        try:
            rel = str(src.relative_to(base_root))
        except ValueError:
            rel = src.name

        chk = check_pdf_for_gate(src, rel)
        if chk["corrupt"]:
            qdest = quarantine_file(src, quarantine_root, "corrupt", base_root)
            summary["quarantined"].append({"path": rel, "reason": chk["corrupt"], "dest": qdest})
            continue

        if chk["mislabeled"]:
            qdest = quarantine_file(src, quarantine_root, "mislabeled", base_root)
            summary["quarantined"].append({"path": rel, "reason": ";".join(chk["mislabeled"]), "dest": qdest})
            continue

        if chk["watermarked"] and args.apply_clean:
            res = cw.clean_single_file(src, rel, backup_root=cw.BACKUP_ROOT)
            if res["status"] == "cleaned":
                entries[res["relPath"]] = {
                    "shaRaw": res["shaRaw"],
                    "shaClean": res["shaClean"],
                    "sizeBefore": res["sizeBefore"],
                    "sizeAfter": res["sizeAfter"],
                    "tiers": res["tiers"],
                    "cleanedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
                summary["watermarked_cleaned"] += 1
            elif res["status"] == "skipped_noop":
                summary["clean"] += 1
            else:
                qdest = quarantine_file(src, quarantine_root, "uncleanable_watermark", base_root)
                summary["failed_clean_quarantined"].append({"path": rel, "reason": res["reason"], "dest": qdest})
        else:
            summary["clean"] += 1

    cw.save_ledger(ledger)
    if args.pending_json and Path(args.pending_json).exists():
        Path(args.pending_json).write_text(json.dumps({"paths": []}), encoding="utf-8")

    cw.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (cw.DATA_DIR / "last_batch_audit.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"[audit-batch] checked={summary['checked']} clean={summary['clean']} "
        f"wm_cleaned={summary['watermarked_cleaned']} quarantined={len(summary['quarantined']) + len(summary['failed_clean_quarantined'])}",
        flush=True,
    )


if __name__ == "__main__":
    main()
