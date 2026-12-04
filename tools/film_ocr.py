#!/usr/bin/env python3
"""Shared local SQLite/FTS5 index of machine-read and OCR'd archive frames across workers.

    python3 tools/film_ocr.py backfill
    python3 tools/film_ocr.py ingest scratch/worker-1/ocr.jsonl --key DGS007640160
    python3 tools/film_ocr.py coverage
    python3 tools/film_ocr.py coverage --key DGS007640160
    python3 tools/film_ocr.py search --surname Ketchey --key DGS007640160
    python3 tools/film_ocr.py search --community rowan-cabarrus-nc --key DGS007640160

Every viewer frame stepped through by fs_film_scan.py, tabular_index.py, or earlier worker
JSONL/OCR runs is stored once in scratch/film_ocr.sqlite under (source_key, image_num, sub_key).
That lets any future search (including across all surnames of an ancestral community at once)
query already-visited pages locally in milliseconds without re-loading pages in the browser.
"""
import argparse
import glob
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import date

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import prior_work as pw  # noqa: E402
import project_config as cfg  # noqa: E402


def default_db_path(project_dir=None):
    base = project_dir or cfg.PROJECT_DIR
    return os.path.join(base, "scratch", "film_ocr.sqlite")


def normalize_source_key(raw):
    """Canonicalize an archive/film identifier (e.g. 'DGS 7640160' -> 'DGS007640160')."""
    if not raw:
        return ""
    s = str(raw).strip()
    if s.startswith("scratch:"):
        return s
    try:
        kind, val, _ = pw.parse_key(s)
        if kind == "dgs":
            return f"DGS{val.zfill(9)}"
        if kind == "film":
            return f"film{val}"
        if kind == "archion":
            return f"Archion{val}"
        if kind == "ancestry":
            return f"Ancestry{val}"
        if kind == "ark":
            return val
        return f"{kind}:{val}"
    except SystemExit:
        return re.sub(r"\s+", "_", s)


def ensure_schema(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pages ("
        "source_key TEXT NOT NULL, "
        "image_num INTEGER NOT NULL, "
        "sub_key TEXT NOT NULL DEFAULT '', "
        "shown_image TEXT DEFAULT '', "
        "url TEXT DEFAULT '', "
        "origin_file TEXT DEFAULT '', "
        "scanned_at TEXT DEFAULT '', "
        "text TEXT NOT NULL, "
        "PRIMARY KEY (source_key, image_num, sub_key))"
    )
    existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(pages)").fetchall()}
    for col_name, col_def in (
        ("sub_key", "TEXT NOT NULL DEFAULT ''"),
        ("shown_image", "TEXT DEFAULT ''"),
        ("url", "TEXT DEFAULT ''"),
        ("origin_file", "TEXT DEFAULT ''"),
        ("scanned_at", "TEXT DEFAULT ''"),
    ):
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE pages ADD COLUMN {col_name} {col_def}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pages_source ON pages (source_key, image_num)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ingested_files ("
        "origin_file TEXT PRIMARY KEY, "
        "mtime_ns INTEGER NOT NULL, "
        "size INTEGER NOT NULL, "
        "source_key TEXT DEFAULT '', "
        "rows_count INTEGER NOT NULL DEFAULT 0)"
    )
    has_fts = True
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5("
            "source_key, image_num UNINDEXED, sub_key UNINDEXED, text)"
        )
    except sqlite3.OperationalError:
        has_fts = False
    return has_fts


def record_pages(db_path, rows):
    """Insert or replace iterable of page dicts into db_path. Returns count written."""
    rows = list(rows)
    if not rows:
        return 0
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10.0)
    try:
        has_fts = ensure_schema(conn)
        written = 0
        today = date.today().isoformat()
        for r in rows:
            skey = normalize_source_key(r.get("source_key", ""))
            img = r.get("image_num")
            text = (r.get("text") or "").strip()
            if not skey or img is None or not text:
                continue
            img_int = int(img)
            sub = str(r.get("sub_key") or "")
            shown = str(r.get("shown_image") or "")
            url = str(r.get("url") or "")
            origin = str(r.get("origin_file") or "")
            dt = str(r.get("scanned_at") or today)
            conn.execute(
                "INSERT OR REPLACE INTO pages "
                "(source_key, image_num, sub_key, shown_image, url, origin_file, scanned_at, text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (skey, img_int, sub, shown, url, origin, dt, text),
            )
            if has_fts:
                conn.execute(
                    "DELETE FROM pages_fts WHERE source_key = ? AND CAST(image_num AS INTEGER) = ? AND sub_key = ?",
                    (skey, img_int, sub),
                )
                conn.execute(
                    "INSERT INTO pages_fts (source_key, image_num, sub_key, text) VALUES (?, ?, ?, ?)",
                    (skey, str(img_int), sub, pw.fold_case(text)),
                )
            written += 1
        conn.commit()
        return written
    finally:
        conn.close()


def get_community(slug):
    for c in cfg.CONFIG.get("communities") or ():
        if c.get("id") == slug or pw.fold(c.get("name", "")) == pw.fold(slug):
            return c
    raise SystemExit(
        f"film_ocr: unknown community {slug!r}; configured communities: "
        + (", ".join(c.get("id", "?") for c in (cfg.CONFIG.get("communities") or ())) or "none")
    )


def build_term_matcher(surnames=(), raw_queries=(), community=None, expand_variants=True):
    """Build (term_to_canonical_dict, compiled_regex) for single or multi-surname scanning."""
    seed_surnames = list(surnames)
    if community:
        comm = get_community(community) if isinstance(community, str) else community
        for s in comm.get("surnames") or ():
            if s not in seed_surnames:
                seed_surnames.append(s)

    term_to_canon = {}
    groups = pw.variant_groups()
    for s in seed_surnames:
        term_to_canon[pw.fold(s)] = s
        if expand_variants:
            for g in groups:
                if any(pw.fold(v) == pw.fold(s) for v in g):
                    for v in g:
                        term_to_canon.setdefault(pw.fold(v), s)

    patterns = []
    for raw_t in sorted(term_to_canon.keys(), key=len, reverse=True):
        esc = re.escape(raw_t)
        patterns.append(rf"(?<![a-z]){esc}s?(?![a-z])")
    for q in raw_queries:
        qf = pw.fold(q.strip())
        if qf:
            term_to_canon.setdefault(qf, q.strip())
            patterns.append(re.escape(qf))

    if not patterns:
        return {}, None
    return term_to_canon, re.compile("|".join(patterns), re.I)


def _match_filename_token_to_candidates(base, candidates):
    """When a worker touched multiple films, match a 3+ digit token in the JSONL filename (e.g. tx162.jsonl -> 007640162)."""
    stem = os.path.splitext(base)[0]
    for tok in re.findall(r"\d{3,}", stem):
        matches = [k for k in candidates if str(k[1]).lstrip("0").endswith(tok.lstrip("0") or tok)]
        if len(matches) == 1:
            return normalize_source_key(pw.key_label(matches[0]).replace(" ", ""))
    return None


def _infer_key_from_context(jsonl_path, project_dir):
    """Infer archive source_key for a worker JSONL from filename, sibling scripts, brief, or dossier."""
    rel = os.path.relpath(jsonl_path, project_dir).replace(os.sep, "/")
    base = os.path.basename(jsonl_path)
    # 1. Explicit key in JSONL filename
    fk = pw.keys_in_filename(base)
    if fk:
        k, _ = fk[0]
        return normalize_source_key(pw.key_label(k).replace(" ", "").replace("collection", ""))
    m_arch = re.search(r"(?<!\d)(\d{6})(?!\d)", base)
    if m_arch and ("bild" in base.lower() or "argon" in base.lower()):
        return f"Archion{m_arch.group(1)}"

    # 2. Check worker directory name -> matching dossier in sources/ or brief in scratch/
    parts = rel.split("/")
    worker = parts[1] if len(parts) >= 3 and parts[0] == "scratch" else ""
    dgs_candidates = []
    if worker:
        # e.g. claude-on-201 -> *-on-201.md; claude-sub-601 -> *-601.md
        m_suf = re.search(r"(on-\d+|sub-\d+|\d{3,4})$", worker)
        suf = m_suf.group(1) if m_suf else worker
        if suf.startswith("sub-"):
            suf = suf[4:]
        context_docs = sorted(glob.glob(os.path.join(project_dir, "sources", f"*{suf}.md")))
        if not context_docs:
            context_docs = sorted(glob.glob(os.path.join(project_dir, "scratch", "*", f"*{suf}*.md")))
        for md in context_docs:
            try:
                txt = open(md, encoding="utf-8", errors="ignore").read(16000)
            except OSError:
                continue
            # Exclude stamped 'Prior work (...)' footer when reading a brief so unrelated films do not pollute candidates
            pw_idx = txt.find("\nPrior work (tools/prior_work.py")
            if pw_idx != -1:
                txt = txt[:pw_idx]
            # If the dossier explicitly mentions this jsonl file, take the DGS on or just before that mention
            idx = txt.find(base)
            if idx != -1:
                window = txt[max(0, idx - 300):idx + 200]
                w_ids = [k for k, _ in pw.ids_in_text(window) if k[0] in ("dgs", "archion", "film")]
                if w_ids:
                    k = w_ids[0]
                    return normalize_source_key(pw.key_label(k).replace(" ", ""))
            for k, _ in pw.ids_in_text(txt):
                if k[0] in ("dgs", "archion", "film") and k not in dgs_candidates:
                    dgs_candidates.append(k)
        if len(dgs_candidates) == 1:
            k = dgs_candidates[0]
            return normalize_source_key(pw.key_label(k).replace(" ", ""))
        if len(dgs_candidates) > 1:
            matched = _match_filename_token_to_candidates(base, dgs_candidates)
            if matched:
                return matched

    # 3. Check sibling .py/.sh files in same worker directory for DGS or ARK URL
    wdir = os.path.dirname(jsonl_path)
    arks = []
    py_candidates = list(dgs_candidates)
    for pat in ("*.py", "*.sh"):
        for pyf in sorted(glob.glob(os.path.join(wdir, pat))):
            try:
                ptxt = open(pyf, encoding="utf-8", errors="ignore").read(8000)
            except OSError:
                continue
            for k, _ in pw.ids_in_text(ptxt):
                if k[0] in ("dgs", "archion", "film") and k not in py_candidates:
                    py_candidates.append(k)
            for m_ark in re.finditer(r"ark:/61903/3:1:[A-Za-z0-9-]+", ptxt):
                if m_ark.group(0) not in arks:
                    arks.append(m_ark.group(0))
    if len(py_candidates) == 1:
        return normalize_source_key(pw.key_label(py_candidates[0]).replace(" ", ""))
    if len(py_candidates) > 1:
        matched = _match_filename_token_to_candidates(base, py_candidates)
        if matched:
            return matched
    if len(arks) == 1 and base in ("scan.jsonl", "minutes.jsonl", "ocr.jsonl"):
        return arks[0]

    return f"scratch:{rel}"


def parse_jsonl_file(path, project_dir, explicit_key=None):
    """Yield page dicts from a JSONL scan file if it holds image/frame OCR text."""
    base = os.path.basename(path).lower()
    if base in ("usage-ledger.jsonl", "fetch-log.jsonl", "transcript.jsonl", "transcript_full.jsonl"):
        return
    inferred_key = normalize_source_key(explicit_key) if explicit_key else None
    rel_origin = os.path.relpath(path, project_dir).replace(os.sep, "/")
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for raw_line in fh:
            raw_line = raw_line.strip()
            if not raw_line or not raw_line.startswith("{"):
                continue
            try:
                obj = json.loads(raw_line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            # Extract frame number across worker conventions
            img_num = None
            for k_img in ("image", "image_num", "img", "n", "req", "bild", "vue", "page", "frame", "idx"):
                v = obj.get(k_img)
                if isinstance(v, int) or (isinstance(v, str) and v.isdigit()):
                    img_num = int(v)
                    break
            # Extract OCR / machine text across worker conventions
            text = None
            for k_txt in ("text", "t", "tx", "txt", "ocr", "reading", "transcript", "body", "content"):
                v = obj.get(k_txt)
                if isinstance(v, str) and v.strip():
                    text = v.strip()
                    break
            if img_num is None or not text:
                continue
            # Clean trailing FamilySearch 'Feedback' chrome noise
            cleaned = re.sub(r"^\|\|\s*", "", text)
            cleaned = re.sub(r"\nFeedback\s*$", "", cleaned).strip()
            if not cleaned or cleaned == "?":
                continue

            row_key = inferred_key
            if not row_key:
                if obj.get("source_key") or obj.get("dgs"):
                    row_key = normalize_source_key(obj.get("source_key") or f"DGS{obj['dgs']}")
                elif obj.get("url"):
                    m_ark = re.search(r"ark:/61903/3:1:[A-Za-z0-9-]+", str(obj["url"]))
                    for k, _ in pw.ids_in_text(str(obj["url"])):
                        if k[0] in ("dgs", "archion", "film"):
                            row_key = normalize_source_key(pw.key_label(k).replace(" ", ""))
                            break
                    if not row_key and m_ark:
                        row_key = m_ark.group(0)
            if not row_key:
                inferred_key = _infer_key_from_context(path, project_dir)
                row_key = inferred_key

            sub_key = ""
            if obj.get("key") and str(obj.get("key")) != str(img_num):
                sub_key = str(obj["key"])
            elif obj.get("piece"):
                sub_key = os.path.splitext(os.path.basename(str(obj["piece"])))[0]

            yield {
                "source_key": row_key,
                "image_num": img_num,
                "sub_key": sub_key,
                "shown_image": str(obj.get("shown_image") or obj.get("shown") or obj.get("cur") or obj.get("label") or ""),
                "url": str(obj.get("url") or ""),
                "origin_file": rel_origin,
                "text": cleaned,
            }


def parse_ocr_txt_file(path, project_dir, explicit_key=None):
    """Yield a page dict from a <image>.ocr.txt file produced by ocr_print.py."""
    try:
        txt = open(path, encoding="utf-8", errors="replace").read().strip()
    except OSError:
        return
    if not txt:
        return
    base = os.path.basename(path)
    skey = normalize_source_key(explicit_key) if explicit_key else ""
    img_num = 0
    fk = pw.keys_in_filename(base)
    if fk:
        k, im = fk[0]
        if not skey:
            skey = normalize_source_key(pw.key_label(k).replace(" ", "").replace("collection", ""))
        if im is not None:
            img_num = im
    if not skey:
        skey = f"ocr:{os.path.relpath(path, project_dir).replace(os.sep, '/')}"
    yield {
        "source_key": skey,
        "image_num": img_num,
        "sub_key": "",
        "shown_image": str(img_num) if img_num else "",
        "url": "",
        "origin_file": os.path.relpath(path, project_dir).replace(os.sep, "/"),
        "text": txt,
    }


def sync_project(project_dir=None, db_path=None, force=False):
    """Incrementally ingest new/modified scratch/**/*.jsonl and sources/**/*.ocr.txt into film_ocr.sqlite."""
    proj = project_dir or cfg.PROJECT_DIR
    db = db_path or default_db_path(proj)
    candidates = []
    seen_real = set()
    for pat, kind in (
        ("scratch/**/*.jsonl", "jsonl"),
        ("scratch/*.jsonl", "jsonl"),
        ("sources/**/*.ocr.txt", "ocr"),
    ):
        for f in sorted(glob.glob(os.path.join(proj, pat), recursive=True)):
            rp = os.path.realpath(f)
            if rp not in seen_real and os.path.isfile(f):
                seen_real.add(rp)
                candidates.append((f, kind))
    if not candidates and not os.path.exists(db):
        return {"files_read": 0, "files_synced": 0, "frames_indexed": 0, "db": db}

    prev = {}
    if not force and os.path.exists(db):
        try:
            conn = sqlite3.connect(db, timeout=5.0)
            try:
                ensure_schema(conn)
                for orig, mt, sz, sk in conn.execute(
                    "SELECT origin_file, mtime_ns, size, source_key FROM ingested_files"
                ).fetchall():
                    prev[orig] = (int(mt), int(sz), str(sk or ""))
            finally:
                conn.close()
        except sqlite3.Error:
            prev = {}

    batch = []
    meta_updates = []
    rekeyed_origins = []
    files_read = 0
    for f, kind in candidates:
        try:
            st = os.stat(f)
        except OSError:
            continue
        rel_f = os.path.relpath(f, proj).replace(os.sep, "/")
        old = prev.get(rel_f)
        if old and old[0] == st.st_mtime_ns and old[1] == st.st_size:
            # Re-check unresolved scratch: keys in case a worker dossier naming the DGS arrived later
            if kind == "jsonl" and old[2].startswith("scratch:"):
                upgraded = _infer_key_from_context(f, proj)
                if upgraded == old[2]:
                    continue
                rekeyed_origins.append((rel_f, old[2]))
            else:
                continue
        rows = list(parse_jsonl_file(f, proj) if kind == "jsonl" else parse_ocr_txt_file(f, proj))
        skey = rows[0]["source_key"] if rows else ""
        meta_updates.append((rel_f, st.st_mtime_ns, st.st_size, skey, len(rows)))
        if rows:
            files_read += 1
            batch.extend(rows)

    if not batch and not meta_updates and not rekeyed_origins:
        return {"files_read": 0, "files_synced": 0, "frames_indexed": 0, "db": db}

    os.makedirs(os.path.dirname(os.path.abspath(db)), exist_ok=True)
    if rekeyed_origins:
        conn = sqlite3.connect(db, timeout=10.0)
        try:
            has_fts = ensure_schema(conn)
            for rel_f, old_key in rekeyed_origins:
                conn.execute("DELETE FROM pages WHERE origin_file = ? AND source_key = ?", (rel_f, old_key))
                if has_fts:
                    conn.execute("DELETE FROM pages_fts WHERE source_key = ?", (old_key,))
            conn.commit()
        finally:
            conn.close()

    written = record_pages(db, batch)
    if meta_updates:
        conn = sqlite3.connect(db, timeout=10.0)
        try:
            ensure_schema(conn)
            conn.executemany(
                "INSERT OR REPLACE INTO ingested_files (origin_file, mtime_ns, size, source_key, rows_count) "
                "VALUES (?, ?, ?, ?, ?)",
                meta_updates,
            )
            conn.commit()
        finally:
            conn.close()
    return {"files_read": files_read, "files_synced": files_read, "frames_indexed": written, "db": db}


def backfill_project(project_dir=None, db_path=None):
    """Scan scratch/**/*.jsonl and sources/**/*.ocr.txt and ingest all frame OCR text."""
    return sync_project(project_dir=project_dir, db_path=db_path, force=True)


def coverage_summary(db_path, key=None):
    """Return list of {source_key, frames, spans, sample_origin} from db_path."""
    if not os.path.exists(db_path):
        return []
    target = normalize_source_key(key) if key else None
    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        ensure_schema(conn)
        if target:
            rows = conn.execute(
                "SELECT source_key, image_num, origin_file FROM pages WHERE source_key = ? ORDER BY image_num",
                (target,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT source_key, image_num, origin_file FROM pages ORDER BY source_key, image_num"
            ).fetchall()
    finally:
        conn.close()
    by_key = defaultdict(list)
    origins = {}
    for sk, im, orig in rows:
        by_key[sk].append(int(im))
        if sk not in origins and orig:
            origins[sk] = orig
    out = []
    for sk in sorted(by_key):
        uniq = sorted(set(by_key[sk]))
        out.append({
            "source_key": sk,
            "frames": len(uniq),
            "spans": pw._compact_int_spans(uniq, max_spans=12),
            "sample_origin": origins.get(sk, ""),
        })
    return out


def search_pages(db_path, surnames=(), raw_queries=(), community=None, key=None,
                 from_img=None, to_img=None, expand_variants=True, include_phonetic=True, limit=200):
    """Search cached OCR frames across surname variants, communities, or raw queries."""
    if not os.path.exists(db_path):
        return []
    term_map, rx = build_term_matcher(
        surnames=surnames, raw_queries=raw_queries, community=community, expand_variants=expand_variants
    )
    if rx is None:
        return []

    skel_to_canon = {}
    if expand_variants and include_phonetic:
        seed_list = list(surnames)
        if community:
            comm = get_community(community) if isinstance(community, str) else community
            for s in comm.get("surnames") or ():
                if s not in seed_list:
                    seed_list.append(s)
        for s in seed_list:
            for sk_code in pw.cross_skeletons(s):
                skel_to_canon.setdefault(sk_code, s)

    target_keys = set()
    if key:
        nk = normalize_source_key(key)
        target_keys.add(nk)
        # Expand crosswalk equivalents as well
        try:
            pk = pw.parse_key(key)
            eq_keys, _, _ = pw.expand_crosswalk([(pk[0], pk[1])], {})
            for ek in eq_keys:
                target_keys.add(normalize_source_key(pw.key_label(ek).replace(" ", "").replace("collection", "")))
        except SystemExit:
            pass

    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        ensure_schema(conn)
        clauses = []
        params = []
        if target_keys:
            clauses.append(f"source_key IN ({','.join('?' for _ in target_keys)})")
            params.extend(sorted(target_keys))
        if from_img is not None:
            clauses.append("image_num >= ?")
            params.append(int(from_img))
        if to_img is not None:
            clauses.append("image_num <= ?")
            params.append(int(to_img))
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"SELECT source_key, image_num, sub_key, url, origin_file, text "
            f"FROM pages {where} ORDER BY source_key, image_num, sub_key",
            tuple(params),
        ).fetchall()
    finally:
        conn.close()

    hits = []
    cap_word_re = re.compile(r"\b[A-ZÄÖÜ][A-Za-zäöüßÄÖÜ]{3,}\b")
    for sk, im, sub, url, orig, text in rows:
        folded = pw.fold_case(text).lower()
        matches = list(rx.finditer(folded))
        matched_canons = []
        first_pos = matches[0].start() if matches else None
        for m in matches:
            w = m.group(0).lower()
            canon = term_map.get(w) or term_map.get(w.rstrip("s")) or m.group(0)
            # Filter lowercase ordinary words like 'file' or 'park' unless capitalized in original text
            if canon.lower() in ("file", "park", "hill", "pool", "white", "little", "brown", "miller"):
                orig_slice = text[m.start():m.end()]
                if not orig_slice or not orig_slice[0].isupper():
                    continue
            if canon not in matched_canons:
                matched_canons.append(canon)
        if skel_to_canon:
            for cw in cap_word_re.finditer(text):
                word = cw.group(0)
                if pw.fold(word) in term_map:
                    continue
                for code in pw.cross_skeletons(word):
                    if code in skel_to_canon:
                        canon = skel_to_canon[code]
                        if canon not in matched_canons:
                            matched_canons.append(canon)
                        if first_pos is None:
                            first_pos = cw.start()
                        break
        if not matched_canons:
            continue
        snip = re.sub(r"\s+", " ", pw.snippet(text.replace("\n", " "), first_pos or 0, width=220))
        hits.append({
            "source_key": sk,
            "image_num": im,
            "sub_key": sub,
            "url": url,
            "origin_file": orig,
            "matched_terms": matched_canons,
            "snippet": snip,
        })
        if limit and len(hits) >= limit:
            break
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None, help="Path to SQLite DB (default: scratch/film_ocr.sqlite)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_bf = sub.add_parser("backfill", help="Ingest all existing scratch/*.jsonl and sources/*.ocr.txt scans")
    p_bf.add_argument("--project", default=None)

    p_sy = sub.add_parser("sync", help="Incrementally ingest new/updated scratch/*.jsonl and sources/*.ocr.txt scans")
    p_sy.add_argument("--project", default=None)
    p_sy.add_argument("--quiet", action="store_true", help="Print only when new frames were indexed")

    p_in = sub.add_parser("ingest", help="Ingest a single JSONL or .ocr.txt file (or folder)")
    p_in.add_argument("path")
    p_in.add_argument("--key", default=None, help="Explicit archive source key, e.g. DGS007640160")

    p_cov = sub.add_parser("coverage", help="Show cached frame ranges by archive source key")
    p_cov.add_argument("--key", default=None)

    p_sr = sub.add_parser("search", help="Search cached OCR frames locally")
    p_sr.add_argument("--surname", action="append", default=[], help="Surname (expanded via surname_variants)")
    p_sr.add_argument("--query", action="append", default=[], help="Exact word or phrase")
    p_sr.add_argument("--community", default=None, help="Community ID in project.json (searches all community surnames)")
    p_sr.add_argument("--key", default=None, help="Restrict to archive source key (crosswalk-aware)")
    p_sr.add_argument("--range", default=None, help="Image range, e.g. 900-1084")
    p_sr.add_argument("--no-variants", action="store_true")
    p_sr.add_argument("--limit", type=int, default=150)

    args = ap.parse_args(argv)
    db = args.db or default_db_path()

    if args.cmd == "backfill":
        res = backfill_project(project_dir=args.project, db_path=db)
        print(f"film_ocr backfill: indexed {res['frames_indexed']} frames from {res['files_read']} files -> {res['db']}")
        return 0

    if args.cmd == "sync":
        res = sync_project(project_dir=args.project, db_path=db, force=False)
        if res["frames_indexed"] or not args.quiet:
            print(f"film_ocr sync: indexed {res['frames_indexed']} new/updated frames from {res['files_synced']} file(s)")
        return 0

    if args.cmd == "ingest":
        proj = cfg.PROJECT_DIR
        target = args.path
        rows = []
        if os.path.isdir(target):
            for f in sorted(glob.glob(os.path.join(target, "**/*.jsonl"), recursive=True)):
                rows.extend(parse_jsonl_file(f, proj, explicit_key=args.key))
            for f in sorted(glob.glob(os.path.join(target, "**/*.ocr.txt"), recursive=True)):
                rows.extend(parse_ocr_txt_file(f, proj, explicit_key=args.key))
        elif target.endswith(".ocr.txt"):
            rows.extend(parse_ocr_txt_file(target, proj, explicit_key=args.key))
        else:
            rows.extend(parse_jsonl_file(target, proj, explicit_key=args.key))
        n = record_pages(db, rows)
        print(f"film_ocr ingest: indexed {n} frames -> {db}")
        return 0

    if args.cmd == "coverage":
        if args.db is None:
            sync_project(db_path=db)
        cov = coverage_summary(db, key=args.key)
        if not cov:
            print("film_ocr coverage: 0 frames indexed (run 'python3 tools/film_ocr.py backfill' first)")
            return 0
        total = sum(r["frames"] for r in cov)
        print(f"film_ocr coverage: {total} unique frames across {len(cov)} source keys")
        for r in cov:
            orig = f"  [{r['sample_origin']}]" if r["sample_origin"] else ""
            print(f"  {r['source_key']:<26} {r['frames']:>5} frames | images {r['spans']}{orig}")
        return 0

    if args.cmd == "search":
        if not (args.surname or args.query or args.community):
            ap.error("search requires at least one of --surname, --query, or --community")
        if args.db is None:
            sync_project(db_path=db)
        lo = hi = None
        if args.range:
            parts = args.range.split("-")
            lo, hi = int(parts[0]), int(parts[-1])
        hits = search_pages(
            db, surnames=args.surname, raw_queries=args.query, community=args.community,
            key=args.key, from_img=lo, to_img=hi, expand_variants=not args.no_variants, limit=args.limit,
        )
        print(f"film_ocr search: {len(hits)} matching frame(s)")
        for h in hits:
            sub = f" ({h['sub_key']})" if h["sub_key"] else ""
            terms = ", ".join(h["matched_terms"])
            print(f"  {h['source_key']} img {h['image_num']}{sub} [{terms}] ({h['origin_file']}): {h['snippet']}")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
