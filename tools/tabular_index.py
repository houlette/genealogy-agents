#!/usr/bin/env python3
"""Extract printed/typed registers, typescripts, or PDF surname folders into a local searchable TSV.

    # Build a searchable TSV from saved typescript pages / .ocr.txt / PDFs:
    python3 tools/tabular_index.py build --glob "sources/*Organ*Lutheran*" --out sources/organ-lutheran-index.tsv \
        --community rowan-cabarrus-nc --key DGS007894547

    # Query a compiled TSV by surname, community, year range, or FAN co-occurrences:
    python3 tools/tabular_index.py query sources/organ-lutheran-index.tsv --community rowan-cabarrus-nc
    python3 tools/tabular_index.py query sources/organ-lutheran-index.tsv --co-occurrences --community rowan-cabarrus-nc

Works for any community's typed church transcripts, decennial tables, printed deed/probate
indexes, city directories, or local history PDFs (zero LLM tokens; uses local .ocr.txt,
pdftotext/pypdf on PDFs, Tesseract on local images when installed, or sidecar transcripts
when images sit in S3). Tracks running 4-digit years across ditto marks so rows below a
year heading inherit the active year instead of becoming undated.
"""
import argparse
import csv
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import film_ocr  # noqa: E402
import prior_work as pw  # noqa: E402
import project_config as cfg  # noqa: E402

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp")
YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d\d)(?!\d)")


def _extract_image_num(path):
    base = os.path.basename(path)
    for k, img in pw.keys_in_filename(base):
        if img is not None:
            return img
    m = re.search(r"(?i)(?:img|bild|vue|page|p)0*(\d+)", base)
    return int(m.group(1)) if m else 0


def _year_from_filename(path):
    m = re.match(r"^(1[5-9]\d\d)(?:-(\d\d|\d{4}))?[-_]", os.path.basename(path))
    return int(m.group(1)) if m else None


def _ocr_single_pdf_page(pdf_path, page_no, lang="eng", dpi=200):
    """Render 1-based page_no of pdf_path and OCR it with Tesseract when available."""
    if not shutil.which("tesseract"):
        return ""
    with tempfile.TemporaryDirectory() as tmpd:
        png_path = os.path.join(tmpd, f"page_{page_no}.png")
        rendered = False
        try:
            import fitz  # type: ignore
            doc = fitz.open(pdf_path)
            try:
                if 1 <= page_no <= len(doc):
                    pix = doc[page_no - 1].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
                    pix.save(png_path)
                    rendered = os.path.exists(png_path)
            finally:
                doc.close()
        except Exception:
            rendered = False
        if not rendered and shutil.which("pdftoppm"):
            prefix = os.path.join(tmpd, "ppm")
            r_ppm = subprocess.run(
                ["pdftoppm", "-png", "-gray", "-r", str(dpi), "-f", str(page_no), "-l", str(page_no), pdf_path, prefix],
                capture_output=True, text=True,
            )
            if r_ppm.returncode == 0:
                cand = sorted(glob.glob(prefix + "*.png"))
                if cand:
                    png_path = cand[0]
                    rendered = True
        if not rendered:
            return ""
        res = subprocess.run(
            ["tesseract", png_path, "stdout", "-l", lang, "--psm", "6"],
            capture_output=True, text=True,
        )
        return res.stdout.strip() if res.returncode == 0 else ""


def extract_pdf_pages(path, min_chars=40, ocr_sparse=False, lang="eng", dpi=200):
    """Return ([(page_no, text), ...], unrecovered_sparse_pages, ocred_pages) for a PDF."""
    raw_pages = None
    if shutil.which("pdftotext"):
        res = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout != "":
            parts = res.stdout.split("\f")
            # pdftotext emits a trailing form-feed after the final page
            if parts and parts[-1] == "":
                parts = parts[:-1]
            raw_pages = parts
    if raw_pages is None:
        try:
            import pypdf  # type: ignore
            reader = pypdf.PdfReader(path)
            raw_pages = [(pg.extract_text() or "") for pg in reader.pages]
        except Exception:
            raw_pages = None
    if raw_pages is None:
        try:
            import fitz  # type: ignore
            doc = fitz.open(path)
            try:
                raw_pages = [pg.get_text("text") for pg in doc]
            finally:
                doc.close()
        except Exception:
            raw_pages = []

    pages_out = []
    unrecovered_sparse = []
    ocred_pages = []
    for idx, raw_txt in enumerate(raw_pages, 1):
        txt = (raw_txt or "").strip()
        non_space = len(re.sub(r"\s+", "", txt))
        garbled = txt.count("\ufffd") > max(3, non_space // 5) if non_space else False
        if non_space < min_chars or garbled:
            if ocr_sparse:
                ocr_txt = _ocr_single_pdf_page(path, idx, lang=lang, dpi=dpi)
                if len(re.sub(r"\s+", "", ocr_txt)) >= max(5, non_space):
                    txt = ocr_txt
                    ocred_pages.append(idx)
                else:
                    unrecovered_sparse.append(idx)
            else:
                unrecovered_sparse.append(idx)
        pages_out.append((idx, txt))
    return pages_out, unrecovered_sparse, ocred_pages


def read_source_text(path, lang="eng"):
    """Extract machine text from .ocr.txt, .txt, .md sidecar, .pdf, or image (via tesseract)."""
    low = path.lower()
    if low.endswith((".ocr.txt", ".txt")):
        with open(path, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
        # Strip standard ocr_print.py banner line if present
        lines = txt.splitlines()
        if lines and lines[0].startswith("Tesseract draft ("):
            lines = lines[1:]
        return "\n".join(lines).strip()

    if low.endswith(".md"):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()

    if low.endswith(".pdf"):
        pages, _, _ = extract_pdf_pages(path, min_chars=0, ocr_sparse=False, lang=lang)
        return "\n".join(t for _, t in pages if t).strip()

    if low.endswith(IMAGE_EXTS):
        ocr_side = os.path.splitext(path)[0] + ".ocr.txt"
        if os.path.exists(ocr_side):
            return read_source_text(ocr_side, lang=lang)
        if shutil.which("tesseract"):
            res = subprocess.run(["tesseract", path, "stdout", "-l", lang, "--psm", "6"],
                                 capture_output=True, text=True)
            if res.returncode == 0:
                return res.stdout.strip()
    return ""


def collect_inputs(globs_list, project_dir=None):
    """Expand globs, preferring full-page images / .ocr.txt / .pdf and falling back to .md sidecars."""
    proj = project_dir or cfg.PROJECT_DIR
    raw_files = []
    seen = set()
    for pat in globs_list:
        full_pat = pat if os.path.isabs(pat) else os.path.join(proj, pat)
        for f in sorted(glob.glob(full_pat, recursive=True)):
            if not os.path.isfile(f):
                continue
            rp = os.path.realpath(f)
            if rp not in seen:
                seen.add(rp)
                raw_files.append(f)

    # Group by stem without -crop / extension so we don't index both a full image and its crop/sidecar twice
    chosen = []
    has_primary_for_stem = set()
    for f in raw_files:
        base = os.path.basename(f)
        if re.search(r"(?i)-crop\b|-crop-", base):
            continue
        if f.lower().endswith(IMAGE_EXTS + (".ocr.txt", ".pdf")):
            stem = re.sub(r"\.ocr\.txt$", "", f, flags=re.I)
            stem = os.path.splitext(stem)[0]
            has_primary_for_stem.add(stem)
            chosen.append(f)

    # Add non-crop .md sidecars only when the image itself is absent locally (e.g. archived in S3)
    for f in raw_files:
        base = os.path.basename(f)
        if not f.lower().endswith(".md") or re.search(r"(?i)-crop\b|-crop-", base):
            continue
        stem = os.path.splitext(f)[0]
        if stem not in has_primary_for_stem:
            chosen.append(f)

    return sorted(chosen, key=lambda p: (_extract_image_num(p), os.path.basename(p)))


def _match_line_surnames(line, term_map, rx, skel_map):
    if not rx and not skel_map:
        return []
    found = []
    folded = pw.fold_case(line).lower()
    if rx:
        for m in rx.finditer(folded):
            w = m.group(0).lower()
            canon = term_map.get(w) or term_map.get(w.rstrip("s")) or m.group(0)
            if canon.lower() in ("file", "park", "hill", "pool", "white", "little", "brown", "miller"):
                orig = line[m.start():m.end()]
                if not orig or not orig[0].isupper():
                    continue
            if canon not in found:
                found.append(canon)
    if skel_map:
        for cw in re.finditer(r"\b[A-ZÄÖÜ][A-Za-zäöüßÄÖÜ]{3,}\b", line):
            word = cw.group(0)
            if pw.fold(word) in term_map:
                continue
            for sk in pw.cross_skeletons(word):
                if sk in skel_map:
                    canon = skel_map[sk]
                    if canon not in found:
                        found.append(canon)
                    break
    return found


def build_tsv(inputs, out_tsv, community=None, surnames=(), source_key=None,
              lang="eng", index_db=None, project_dir=None, ocr_sparse_pdf=False, min_pdf_chars=40):
    """Extract lines with running-year tracking into out_tsv (and optionally index_db)."""
    proj = project_dir or cfg.PROJECT_DIR
    seed_surns = list(surnames)
    if community:
        comm = film_ocr.get_community(community) if isinstance(community, str) else community
        for s in comm.get("surnames") or ():
            if s not in seed_surns:
                seed_surns.append(s)
    if not seed_surns:
        # Default to all configured surname_variants canonical leads
        for g in pw.variant_groups():
            if g and g[0] not in seed_surns:
                seed_surns.append(g[0])

    term_map, rx = film_ocr.build_term_matcher(surnames=seed_surns, expand_variants=True)
    skel_map = {}
    for s in seed_surns:
        for sk in pw.cross_skeletons(s):
            skel_map.setdefault(sk, s)

    os.makedirs(os.path.dirname(os.path.abspath(out_tsv)) or ".", exist_ok=True)
    rows_written = 0
    pages_read = 0
    ocr_batch = []
    sparse_pdfs = []
    ocred_pdfs = []
    running_year = None

    with open(out_tsv, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(["source_file", "image_num", "inferred_year", "line_no", "matched_surnames", "text"])

        for fpath in inputs:
            rel_f = os.path.relpath(fpath, proj).replace(os.sep, "/")
            f_year = _year_from_filename(fpath)
            if f_year:
                running_year = f_year

            if fpath.lower().endswith(".pdf"):
                pdf_pages, sparse_pnos, ocred_pnos = extract_pdf_pages(
                    fpath, min_chars=min_pdf_chars, ocr_sparse=ocr_sparse_pdf, lang=lang
                )
                if sparse_pnos:
                    sparse_pdfs.append((rel_f, sparse_pnos))
                if ocred_pnos:
                    ocred_pdfs.append((rel_f, ocred_pnos))
                page_units = [(pno, ptxt, os.path.basename(fpath)) for pno, ptxt in pdf_pages if ptxt]
                if page_units:
                    pages_read += len(page_units)
            else:
                txt = read_source_text(fpath, lang=lang)
                if not txt:
                    continue
                pages_read += 1
                page_units = [(_extract_image_num(fpath), txt, "")]

            for img_num, txt, sub_k in page_units:
                if index_db:
                    fk = pw.keys_in_filename(os.path.basename(fpath))
                    skey = (film_ocr.normalize_source_key(source_key) if source_key
                            else (film_ocr.normalize_source_key(pw.key_label(fk[0][0]).replace(" ", "")) if fk
                                  else f"tabular:{os.path.basename(out_tsv)}"))
                    ocr_batch.append({
                        "source_key": skey,
                        "image_num": img_num or pages_read,
                        "sub_key": sub_k,
                        "origin_file": rel_f,
                        "text": txt,
                    })

                for line_no, raw_line in enumerate(txt.splitlines(), 1):
                    clean = raw_line.strip()
                    if not clean:
                        continue
                    # Skip markdown provenance metadata lines in .md sidecars while reading transcript text
                    if fpath.lower().endswith(".md") and clean.startswith(("- **URL", "- **Saved", "- **Collection")):
                        continue
                    yrs = [int(y) for y in YEAR_RE.findall(clean) if 1500 <= int(y) <= 1950]
                    if yrs:
                        running_year = yrs[0]
                    matched = _match_line_surnames(clean, term_map, rx, skel_map)
                    writer.writerow([
                        rel_f,
                        str(img_num) if img_num else "",
                        str(running_year) if running_year else "",
                        str(line_no),
                        ",".join(matched),
                        clean,
                    ])
                    rows_written += 1

    if index_db and ocr_batch:
        film_ocr.record_pages(index_db, ocr_batch)

    return {
        "pages_read": pages_read,
        "rows_written": rows_written,
        "out": out_tsv,
        "sparse_pdfs": sparse_pdfs,
        "ocred_pdfs": ocred_pdfs,
    }


def query_tsv(tsv_path, surnames=(), query_str="", community=None, year_range=None,
              co_occurrences=False, limit=150):
    """Query a built TSV by surname/community, year range, or multi-family co-occurrences."""
    if not os.path.exists(tsv_path):
        raise SystemExit(f"tabular_index: TSV file not found: {tsv_path}")

    seed_surns = list(surnames)
    if community:
        comm = film_ocr.get_community(community) if isinstance(community, str) else community
        for s in comm.get("surnames") or ():
            if s not in seed_surns:
                seed_surns.append(s)

    term_map, rx = film_ocr.build_term_matcher(
        surnames=seed_surns, raw_queries=([query_str] if query_str else ()), expand_variants=True
    )
    skel_map = {sk: s for s in seed_surns for sk in pw.cross_skeletons(s)}

    y0 = y1 = None
    if year_range:
        parts = year_range.split("-")
        y0, y1 = int(parts[0]), int(parts[-1])

    hits = []
    with open(tsv_path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            yr_str = row.get("inferred_year") or ""
            if y0 is not None and yr_str.isdigit():
                yr = int(yr_str)
                if not (y0 <= yr <= y1):
                    continue
            line = row.get("text") or ""
            stored = [x for x in (row.get("matched_surnames") or "").split(",") if x]
            matched = _match_line_surnames(line, term_map, rx, skel_map) if (seed_surns or query_str) else stored
            if query_str and pw.fold(query_str) not in pw.fold(line):
                continue
            if co_occurrences:
                fams = matched if (seed_surns or query_str) else stored
                if len(fams) < 2:
                    continue
                matched = fams
            elif (seed_surns or query_str) and not matched:
                continue
            hits.append({
                "source_file": row.get("source_file", ""),
                "image_num": row.get("image_num", ""),
                "inferred_year": yr_str,
                "line_no": row.get("line_no", ""),
                "matched_surnames": matched,
                "text": line,
            })
            if limit and len(hits) >= limit:
                break
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("build", help="Extract images/.ocr.txt/.pdf/.md into a searchable TSV")
    p_b.add_argument("--glob", action="append", required=True, dest="globs", help="Input file glob (repeatable)")
    p_b.add_argument("--out", required=True, help="Output .tsv path")
    p_b.add_argument("--community", default=None, help="Community slug in project.json")
    p_b.add_argument("--surname", action="append", default=[])
    p_b.add_argument("--key", default=None, help="Archive key when also indexing into film_ocr.sqlite")
    p_b.add_argument("--lang", default="eng", help="Tesseract language code (default: eng)")
    p_b.add_argument("--ocr-sparse-pdf", action="store_true",
                     help="Render and OCR sparse/image-only PDF pages (< --min-pdf-chars) via Tesseract")
    p_b.add_argument("--min-pdf-chars", type=int, default=40,
                     help="Minimum non-whitespace chars per PDF page before flagging as sparse/image-only (default: 40)")
    p_b.add_argument("--no-film-ocr", action="store_true", help="Skip indexing full pages into film_ocr.sqlite")
    p_b.add_argument("--db", default=None)

    p_q = sub.add_parser("query", help="Search a built TSV for surnames, years, or FAN co-occurrences")
    p_q.add_argument("tsv")
    p_q.add_argument("--surname", action="append", default=[])
    p_q.add_argument("--query", default="")
    p_q.add_argument("--community", default=None)
    p_q.add_argument("--year", default=None, help="Year or range, e.g. 1805-1820")
    p_q.add_argument("--co-occurrences", action="store_true",
                     help="Return rows where 2+ distinct community/queried surnames appear together (sponsors/bondsmen)")
    p_q.add_argument("--limit", type=int, default=150)

    args = ap.parse_args(argv)
    if args.cmd == "build":
        inputs = collect_inputs(args.globs)
        db = None if args.no_film_ocr else (args.db or film_ocr.default_db_path())
        res = build_tsv(
            inputs, args.out, community=args.community, surnames=args.surname,
            source_key=args.key, lang=args.lang, index_db=db,
            ocr_sparse_pdf=args.ocr_sparse_pdf, min_pdf_chars=args.min_pdf_chars,
        )
        print(f"tabular_index build: {res['pages_read']} source(s) -> {res['rows_written']} rows in {res['out']}")
        if res.get("ocred_pdfs"):
            n_ocred = sum(len(ps) for _, ps in res["ocred_pdfs"])
            print(f"tabular_index ocr-sparse-pdf: OCR'd {n_ocred} sparse PDF page(s) across {len(res['ocred_pdfs'])} file(s)")
        if res.get("sparse_pdfs"):
            n_sparse = sum(len(ps) for _, ps in res["sparse_pdfs"])
            msg_lines = [
                f"WARNING tabular_index: {n_sparse} sparse/image-only PDF page(s) (<{args.min_pdf_chars} chars) "
                f"across {len(res['sparse_pdfs'])} file(s) had little or no embedded text "
                "(do not draw negative conclusions; re-run with --ocr-sparse-pdf to OCR them):"
            ]
            for rel_f, pnos in res["sparse_pdfs"][:10]:
                shown = ", ".join(map(str, pnos[:12])) + (f" (+{len(pnos) - 12} more)" if len(pnos) > 12 else "")
                msg_lines.append(f"  {rel_f}: pp. {shown}")
            if len(res["sparse_pdfs"]) > 10:
                msg_lines.append(f"  ... and {len(res['sparse_pdfs']) - 10} more PDF file(s)")
            print("\n".join(msg_lines), file=sys.stderr)
        return 0

    if args.cmd == "query":
        hits = query_tsv(
            args.tsv, surnames=args.surname, query_str=args.query, community=args.community,
            year_range=args.year, co_occurrences=args.co_occurrences, limit=args.limit,
        )
        print(f"tabular_index query: {len(hits)} row(s)")
        for h in hits:
            yr = f" [{h['inferred_year']}]" if h["inferred_year"] else ""
            fams = f" ({', '.join(h['matched_surnames'])})" if h["matched_surnames"] else ""
            print(f"  {h['source_file']}:L{h['line_no']}{yr}{fams}: {h['text']}")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
