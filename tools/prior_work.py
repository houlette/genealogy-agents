#!/usr/bin/env python3
"""Find the earlier work on a person, surname, place or record before tasking a worker.

    python3 tools/prior_work.py --person @I565@ --place Musterkreis --year 1780-1800
    python3 tools/prior_work.py --surname Kornwieser --place Beispielheim
    python3 tools/prior_work.py --key DGS007654321:671-683     # one film, some images
    python3 tools/prior_work.py --key 123457:46                # Archion viewer, Bild 46
    python3 tools/prior_work.py --person @I565@ --brief-block  # the block a brief must carry
    python3 tools/prior_work.py --stale                        # open lists naming saved images
    python3 tools/prior_work.py --person @I565@ --coverage     # only the searches already recorded
    python3 tools/prior_work.py --check-plan sources/2026-11-30-seiler-search-plan.md

Run it before writing any retrieval brief, and paste the --brief-block output
into the brief. The hook .claude/hooks/prior_work_guard.py and tools/dispatch.py
refuse a retrieval brief without that block (see check_brief below).

Run --check-plan on a search plan, or on any list of sources "not yet
searched", before anyone acts on it. A plan is written from what its author
remembers, and that is how finished work gets planned a second time. The check
names the people from the @I...@ IDs in the plan and prints what the project
already holds for each thing the plan mentions: the identifiers (films,
viewers, collections), the books and volumes, the years, and the plan's own
statements that something is "not opened" or "never searched", then every
Coverage: line for those people. Correct the plan, then add the line the check
prints ("Prior work checked ..."); tools/verify.py and the hook
.claude/hooks/plan_guard.py point out a plan without it.

The search is the same every time, so it does not depend on the terms the
person tasking the worker happens to choose. It widens the query first:

- names: every NAME and SURN in tree.ged for each --person, each group of
  surname_variants in project.json that holds a name, and the words in the
  corpus with the same Koelner Phonetik code (a phonetic code made for German
  names), shown apart as "sound-alikes";
- places: the record identifiers (DGS and film numbers, Archion viewer
  numbers, Ancestry collections) in the file names of sources/ that name the
  place, and those written just after the place in the logs and dossiers.

It then searches the research logs, open-questions.md, tasks.md,
sources-index.md, every .md under sources/, the earlier briefs (briefs_glob in
project.json), the image paths on disk and in the archive manifest, and the
citations on each --person in tree.ged. The output, newest first in each part:

  saved     images already in sources/ (or in the manifest), by identifier and image
  coverage  the Coverage: lines about these people: each search already recorded,
            with its scope and result, grouped by the source searched
  registers each identifier: how often it is mentioned, the image ranges written
            next to it, and the Coverage: lines of the dossiers
  text      the lines that mention the names or IDs, grouped by file, best first
  tree      the sources/ files the people given already cite

Nothing is cut off silently: every capped list says how many it left out, and
--full prints everything. Dossiers should record each register range read as

  Coverage: DGS007654321 img 671-683 | Musterkreis court minutes Nov 1794-May 1795 | Seiler will probate | none found | claude-sub-58, 2026-11-22

so that this tool can report it exactly. A search with no register behind it
(a website's name search, a newspaper search, a match list) is recorded the
same way, with the site and collection in the first field.
"""
import argparse
import glob
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_config as cfg  # noqa: E402

PROJECT = cfg.PROJECT_DIR
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".webp", ".pdf")
BLOCK_RE = re.compile(r"Prior work \(tools/prior_work\.py, (\d{4}-\d{2}-\d{2})[^)]*\): *(.*)")
BRIEF_ID_RE = re.compile(r"@I\d+@")
COVERAGE_RE = re.compile(r"^\s*(?:[-*]\s*)?Coverage:\s*")
PLAN_NAME_RE = re.compile(r"(?i)(?:^|[-_. ])plan(?:[-_. ]|$)")
PLAN_STAMP_RE = re.compile(r"Prior work checked \(tools/prior_work\.py --check-plan, (\d{4}-\d{2}-\d{2})\): *(.*)")
BOOK_RE = re.compile(r"\b(?:[Bb]ook|Bk\.?|[Vv]ol\.?|[Vv]olume|[Bb]and|[Ll]iber)\s+([A-Z]{1,2}|\d{1,3})\b"
                     r"(?:,?\s*(?:pp?\.|pages?|S\.|fol\.)\s*(\d{1,4}))?")
OPEN_CLAIM_RE = re.compile(
    r"(?i)\b(?:not (?:yet |been |yet been )?(?:opened|read|searched|saved|checked|seen|consulted|used|done|started|tried)"
    r"|unopened|unread|unsearched|untouched|unexamined|never (?:been )?(?:opened|read|searched|consulted|used|checked)"
    r"|nothing (?:in|has)\b[^.]{0,60}\b(?:used|searched|touched)|none (?:has|have) been (?:searched|read|opened)"
    r"|index only|still to (?:read|search|open|fetch)|to be (?:read|searched|opened|fetched))\b")


# ---------------------------------------------------------------- phonetics

@lru_cache(maxsize=200000)
def _fold_word(text):
    return _fold(text)


def fold(text):
    if len(text) < 40:
        return _fold_word(text)
    return _fold(text)


def _fold(text):
    """Lower-case ASCII, umlauts written out as in file names (oe for ö), accents dropped."""
    return fold_case(text).lower()


def fold_case(text):
    """ASCII with the case kept: umlauts written out as in file names (oe for ö), accents dropped."""
    if text.isascii():
        return text
    for a, b in (("ß", "ss"), ("ẞ", "SS"), ("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")):
        text = text.replace(a, b)
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


@lru_cache(maxsize=None)
def koelner(word):
    """Koelner Phonetik code of a word ('Seyler' and 'Seiler' both give '857')."""
    w = re.sub("[^A-Z]", "", fold(word).upper())
    codes = []
    for i, c in enumerate(w):
        prev = w[i - 1] if i else ""
        nxt = w[i + 1] if i + 1 < len(w) else ""
        if c in "AEIJOUY":
            code = "0"
        elif c == "H":
            continue
        elif c == "B":
            code = "1"
        elif c == "P":
            code = "3" if nxt == "H" else "1"
        elif c in "DT":
            code = "8" if nxt in ("C", "S", "Z") and nxt else "2"
        elif c in "FVW":
            code = "3"
        elif c in "GKQ":
            code = "4"
        elif c == "C":
            if i == 0:
                code = "4" if nxt and nxt in "AHKLOQRUX" else "8"
            else:
                code = "8" if prev in ("S", "Z") or not nxt or nxt not in "AHKOQUX" else "4"
        elif c == "X":
            code = "8" if prev in ("C", "K", "Q") and prev else "48"
        elif c == "L":
            code = "5"
        elif c in "MN":
            code = "6"
        elif c == "R":
            code = "7"
        elif c in "SZ":
            code = "8"
        else:
            continue
        codes.append(code)
    out = []
    for ch in "".join(codes):
        if not out or out[-1] != ch:
            out.append(ch)
    s = "".join(out)
    return s[:1] + s[1:].replace("0", "") if s else ""


# ---------------------------------------------------------------- identifiers

def norm_num(n):
    return n.lstrip("0") or "0"


def parse_key(text):
    """'DGS007654321:671-683' -> ('dgs', '7654321', (671, 683)). Bare 6 digits is an Archion viewer."""
    text = text.strip()
    rng = None
    m = re.match(r"(.*?):(\d+)(?:-(\d+))?$", text)
    if m and not text.lower().startswith("ark:"):
        text, a, b = m.group(1), int(m.group(2)), int(m.group(3) or m.group(2))
        rng = (a, b)
    t = text.replace(" ", "")
    for kind, pat in (("dgs", r"(?i)dgs0*(\d{6,9})$"), ("film", r"(?i)film0*(\d{5,8})$"),
                      ("archion", r"(?i)(?:archion-?)?(\d{6})$"), ("ancestry", r"(?i)(?:ancestry|collection|dbid)-?(\d{3,5})$")):
        m = re.match(pat, t)
        if m:
            return (kind, norm_num(m.group(1)), rng)
    if t.lower().startswith("ark:"):
        return ("ark", t, rng)
    m = re.match(r"0*(\d{7,9})$", t)
    if m:
        return ("dgs", norm_num(m.group(1)), rng)
    raise SystemExit(f"prior_work: cannot read the identifier {text!r}; write it like DGS007654321, film1234567, 123457 (Archion), Ancestry9061 or ark:/...")


def key_label(k):
    kind, num = k[0], k[1]
    return {"dgs": f"DGS {num.zfill(9)}", "film": f"film {num}", "archion": f"Archion {num}",
            "ancestry": f"Ancestry collection {num}", "ark": num}[kind]


def key_regex(k):
    kind, num = k[0], k[1]
    if kind in ("dgs", "film"):
        return re.compile(rf"(?<!\d)0*{num}(?!\d)")
    if kind == "archion":
        return re.compile(rf"(?<!\d){num}(?!\d)")
    if kind == "ancestry":
        return re.compile(rf"(?i)(?:ancestry[- ]?(?:collection )?|collection |dbid=|coll\. ?){num}(?!\d)")
    return re.compile(re.escape(num))


def keys_in_filename(name):
    """Identifiers and image numbers in a sources/ file name."""
    out = []
    m = re.search(r"(?i)DGS0*(\d{6,9})", name)
    if m:
        img = re.search(r"(?i)img0*(\d+)", name[m.end():]) or re.search(r"(?i)img0*(\d+)", name)
        out.append((("dgs", norm_num(m.group(1))), int(img.group(1)) if img else None))
    m = re.search(r"(?i)film0*(\d{5,8})", name)
    if m:
        img = re.search(r"(?i)img0*(\d+)", name)
        out.append((("film", norm_num(m.group(1))), int(img.group(1)) if img else None))
    m = re.search(r"(?i)(?:Archion-)(\d{6})|(?<!\d)(\d{6})-(?:Bild|spread)|Bild\d+-(\d{6})(?!\d)", name)
    if m:
        img = re.search(r"(?i)Bild0*(\d+)", name)
        out.append((("archion", m.group(1) or m.group(2) or m.group(3)), int(img.group(1)) if img else None))
    m = re.search(r"(?i)Ancestry-(\d{3,5})(?!\d)", name)
    if m:
        img = re.search(r"(?i)img(\d+_0*(\d+))", name)
        out.append((("ancestry", norm_num(m.group(1))), int(img.group(2)) if img else None))
    return out


TEXT_ID_PATTERNS = (
    ("dgs", re.compile(r"(?i)DGS[ #:]*0*(\d{6,9})")),
    ("film", re.compile(r"(?i)\bfilm[ #:]*0*(\d{5,8})")),
    ("archion", re.compile(r"(?i)Archion[- ,]*(?:viewer )?(\d{6})(?!\d)")),
    ("archion", re.compile(r"(?i)(?:viewer|Bestand) ?(\d{6})(?!\d)")),
    ("archion", re.compile(r"(?<![\d/])(\d{6})(?!\d)(?=,? Bild)")),
    ("archion?", re.compile(r"\((\d{6})\)")),
    ("ancestry", re.compile(r"(?i)(?:Ancestry(?: collection)?|collection|dbid=)[ ]?(\d{3,5})(?!\d)")),
)

RANGE_RE = re.compile(r"(?i)\b(?:images?|imgs?|img|Bild(?:er)?|pages?|pp?\.)\s*0*(\d{1,4})(?!\d)(?:\s*(?:-|–|to|and)\s*0*(\d{1,4})(?!\d))?")


def ids_in_text(text):
    out = []
    loose_ok = "archion" in text.lower() or "bild" in text.lower()
    for kind, pat in TEXT_ID_PATTERNS:
        if kind == "archion?":
            if not loose_ok:
                continue
            kind = "archion"
        for m in pat.finditer(text):
            out.append(((kind, norm_num(m.group(1)) if kind != "archion" else m.group(1)), m.start()))
    return out


# ---------------------------------------------------------------- corpus

def rel(path):
    return os.path.relpath(path, PROJECT)


def corpus_files():
    conf = cfg.CONFIG
    pats = ["research-log*.md", "open-questions.md", "tasks.md", "sources-index.md",
            "sources/*.md", "sources/**/*.md"]
    pats += conf.get("briefs_glob") or ["scratch/*/*brief*.md"]
    seen, out = set(), []
    for p in pats:
        for f in sorted(glob.glob(os.path.join(PROJECT, p), recursive=True)):
            if f not in seen and os.path.isfile(f):
                seen.add(f)
                out.append(f)
    return out


def image_paths():
    """Image paths in sources/ on disk and in the archive manifest."""
    paths = set()
    src = os.path.join(PROJECT, "sources")
    for dirpath, _, files in os.walk(src):
        for f in files:
            if f.lower().endswith(IMAGE_EXT):
                paths.add(rel(os.path.join(dirpath, f)))
    manifest = os.path.join(PROJECT, (cfg.CONFIG.get("archive") or {}).get("manifest", "sources-manifest.tsv"))
    if os.path.exists(manifest):
        for line in open(manifest, encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            p = line.split("\t")[0]
            if p.lower().endswith(IMAGE_EXT):
                paths.add(p)
    return sorted(paths)


def file_date(path):
    m = re.search(r"(20\d\d-\d\d-\d\d)", os.path.basename(path))
    if m:
        return m.group(1)
    try:
        return datetime.fromtimestamp(os.path.getmtime(os.path.join(PROJECT, path))).strftime("%Y-%m-%d")
    except OSError:
        return ""


def line_date(line, fallback):
    m = re.match(r"\s*[-*]?\s*(20\d\d-\d\d-\d\d)", line)
    return m.group(1) if m else fallback


def load_corpus():
    out = []
    for f in corpus_files():
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
            cased = [fold_case(l) for l in lines]
            out.append((rel(f), lines, cased, [c.lower() for c in cased]))
        except OSError:
            continue
    return out


# ---------------------------------------------------------------- query expansion

def tree_people(ids):
    if not ids:
        return {}
    import person
    recs = person.load()
    out = {}
    for pid in ids:
        rec = recs.get(pid)
        if not rec:
            raise SystemExit(f"prior_work: {pid} is not in {cfg.CONFIG['tree']}")
        out[pid] = rec
    return out


def surnames_of(rec):
    names = []
    for _, line in rec["lines"]:
        m = re.match(r"^1 NAME .*?/([^/]+)/", line)
        if m:
            names.append(m.group(1).strip())
        m = re.match(r"^2 SURN (.+)", line)
        if m:
            names.append(m.group(1).strip())
    out = []
    for n in names:
        for part in re.split(r"[ ,]+(?:or|alias|genannt)?[ ,]*", n):
            if len(part) >= 3 and part not in out:
                out.append(part)
    return out


def cited_files(rec):
    out = []
    for _, line in rec["lines"]:
        for m in re.finditer(r"sources/[^\s,;()\]]+", line):
            p = m.group(0).rstrip(".:")
            if p not in out:
                out.append(p)
    return out


def variant_groups():
    return [list(g) for g in (cfg.CONFIG.get("surname_variants") or []) if g]


def expand_names(names):
    exact = []
    groups = variant_groups()
    for n in names:
        for x in [n] + [v for g in groups if any(fold(v) == fold(n) or fold(n).startswith(fold(v)) and len(v) >= 5 for v in g) for v in g]:
            if fold(x) not in {fold(e) for e in exact}:
                exact.append(x)
    return exact


WORD_RE = re.compile(r"[A-ZÄÖÜ][A-Za-zäöüßÄÖÜéèàç]{2,}")


def sound_alikes(names, corpus, image_list, limit=12):
    codes = defaultdict(set)
    for n in names:
        c = koelner(n)
        if len(c.lstrip("0")) >= 3:
            codes[c].add(_initial(n))
    if not codes:
        return []
    counts = Counter()
    known = {fold(n) for n in names}
    words = Counter()
    for _, lines, _c, _f in corpus:
        for line in lines:
            words.update(WORD_RE.findall(line))
    for w, n in words.items():
        c = koelner(w)
        if c in codes and _initial(w) in codes[c] and fold(w) not in known:
            counts[w] += n
    for p in image_list:
        for w in WORD_RE.findall(os.path.basename(p)):
            c = koelner(w)
            if c in codes and _initial(w) in codes[c] and fold(w) not in known:
                counts[w] += 1
    merged = Counter()
    for w, n in counts.items():
        merged[w] += n
    return [w for w, _ in merged.most_common(limit)]


def _initial(word):
    """First letter, for screening sound-alikes ('Kaitel' for Weidel, not 'Cattle')."""
    return fold(word)[:1]


def word_like(terms, corpus):
    """The terms used more often as ordinary words than as names in the corpus
    ('File' in 'Files:' and 'file'), which name_regex then matches only after a
    given name or between hyphens, as in 'Michael File' or '-File-'."""
    out = set()
    for t in terms:
        f = fold_case(t)
        low = re.compile(rf"(?<![A-Za-z]){re.escape(f.lower())}s?(?![A-Za-z])")
        cap = re.compile(rf"(?<![A-Za-z]){re.escape(f[:1].upper() + f[1:])}s?(?![A-Za-z])")
        nl = nc = 0
        for _, _l, cased, _f in corpus:
            for c in cased:
                if f[1:].lower() in c.lower():
                    nl += len(low.findall(c))
                    nc += len(cap.findall(c))
        if nl > nc:
            out.add(t)
    return out


def name_regex(terms, wordlike=()):
    """Matches a surname written as a name (capitalized or in capitals), so that a
    surname that is also a word ('File', 'Park', 'Miller') does not match the word."""
    if not terms:
        return None
    alts = set()
    for t in terms:
        f = fold_case(t)
        cap = f[:1].upper() + f[1:]
        if t in wordlike:
            alts.add(r"(?:(?<![A-Za-z])[A-Z][a-z]+\.? |(?<![A-Za-z])[A-Z]\. |-)" + re.escape(cap) + r"(?=[-_ ,;.)'\]]|$)")
        else:
            alts.add(r"(?<![A-Za-z])" + re.escape(cap) + r"[a-z]{0,3}(?![A-Za-z])")
        alts.add(r"(?<![A-Za-z])" + re.escape(f.upper()) + r"[A-Z]{0,3}(?![A-Za-z])")
    return re.compile("|".join(sorted(alts, key=len, reverse=True)))


def place_keys(places, corpus, image_list):
    """Identifiers tied to each place: in sources/ file names naming the place,
    and written within 120 characters after the place in the text."""
    found = Counter()
    for place in places:
        pf = fold(place)
        for p in image_list:
            if pf in fold(os.path.basename(p)):
                for k, _ in keys_in_filename(os.path.basename(p)):
                    found[k] += 3
        for _, lines, _c, folded in corpus:
            for line, fl in zip(lines, folded):
                if pf not in fl:
                    continue
                start = fl.find(pf)
                while start != -1:
                    window = line[start:start + len(place) + 120]
                    for k, _ in ids_in_text(window):
                        found[k] += 1
                    start = fl.find(pf, start + 1)
    return [k for k, _ in found.most_common()]


# ---------------------------------------------------------------- search

def snippet(line, pos, width=260):
    line = line.strip()
    if len(line) <= width:
        return line
    start = max(0, min(pos - width // 3, len(line) - width))
    s = line[start:start + width]
    return ("..." if start else "") + s + ("..." if start + width < len(line) else "")


def years_in(line):
    return [int(y) for y in re.findall(r"(?<!\d)(1[5-9]\d\d)(?!\d)", line)]


def search(q, corpus, image_list):
    res = {"saved": [], "registers": defaultdict(lambda: {"mentions": 0, "ranges": [], "coverage": []}),
           "text": defaultdict(list), "sounds": {}, "saved_sound": [], "coverage": []}
    nre = name_regex(q["names"], q.get("wordlike", ()))
    sre = name_regex(q["sounds"])
    idre = re.compile("|".join(re.escape(i) for i in q["ids"])) if q["ids"] else None
    places = [fold(p) for p in q["places"]]
    all_keys = q["keys"] + [k for k in q["place_keys"] if k not in q["keys"]]
    kres = [(k, key_regex(k), k[1] if k[0] != "ark" else k[1][:12]) for k in all_keys]
    y0, y1 = q["years"] or (None, None)

    # saved images
    for p in image_list:
        base = os.path.basename(p)
        if re.search(r"(?i)-crop\b|-crop-", base):
            continue
        fb = fold_case(base)
        hit_name = bool(nre and nre.search(fb))
        if not hit_name and sre and sre.search(fb):
            res["saved_sound"].append(p)
        fkeys = keys_in_filename(base)
        hit_key = None
        for k, img in fkeys:
            if k in q["keys"]:
                rng = q["key_ranges"].get(k)
                if rng is None or img is None or rng[0] <= img <= rng[1]:
                    hit_key = (k, img)
        if hit_name or hit_key:
            k, img = hit_key or (fkeys[0] if fkeys else (None, None))
            res["saved"].append((p, k, img, bool(hit_key), file_date(p)))

    # text
    for path, lines, cased, folded in corpus:
        fdate = file_date(path)
        # A dossier is "about" the people when its name or its first lines name them; its
        # Coverage: lines then count even where the line itself gives only the record set.
        head = "\n".join(cased[:15])
        about = bool((nre and (nre.search(fold_case(os.path.basename(path))) or nre.search(head)))
                     or (idre and idre.search("\n".join(lines[:15]))))
        quoted = False
        for n, (line, fc, fl) in enumerate(zip(lines, cased, folded), 1):
            # A brief quotes earlier output of this tool between its 'Prior work (' line and
            # 'End of prior work.'; those lines are copies, not work, and briefs that quote
            # briefs would otherwise multiply every hit.
            if quoted:
                if line.startswith("End of prior work."):
                    quoted = False
                continue
            if BLOCK_RE.match(line):
                quoted = True
                continue
            score, pos, why = 0, None, []
            m = nre.search(fc) if nre else None
            if m:
                score += 2
                pos = m.start()
                why.append("name")
            elif sre:
                m = sre.search(fc)
                if m:
                    score += 1
                    pos = m.start()
                    why.append("sound-alike")
                    word = re.match(r"[A-Za-z]+", fc[m.start():]).group(0).lower()
                    res["sounds"].setdefault(word, []).append((line_date(line, fdate), path, n, snippet(line, m.start(), 200)))
            if idre:
                m = idre.search(line)
                if m:
                    score += 3
                    pos = m.start() if pos is None else pos
                    why.append("id")
            key_hit = False
            for k, kre, needle in kres:
                if needle not in line:
                    continue
                if k not in q["keys"] and score == 0:
                    continue
                km = kre.search(line)
                if not km:
                    continue
                key_hit = True
                reg = res["registers"][k]
                reg["mentions"] += 1
                if COVERAGE_RE.match(line):
                    reg["coverage"].append((path, n, line.strip(), fdate))
                tail = line[km.end():km.end() + 200]
                for r in RANGE_RE.finditer(tail):
                    a = int(r.group(1))
                    b = int(r.group(2)) if r.group(2) else a
                    reg["ranges"].append((a, b, path, n, line_date(line, fdate)))
                    break
                if k in q["keys"]:
                    score += 3
                    pos = km.start() if pos is None else pos
                    why.append("key")
            if COVERAGE_RE.match(line) and (score or about):
                res["coverage"].append((path, n, COVERAGE_RE.sub("", line, 1).strip(), line_date(line, fdate),
                                        bool(score and why != ["sound-alike"])))
            if score == 0:
                continue
            if key_hit and "key" not in why:
                score += 1
                why.append("place register")
            if places and any(p in fl for p in places):
                score += 1
                why.append("place")
            if y0 is not None and any(y0 <= y <= y1 for y in years_in(line)):
                score += 1
                why.append("year")
            res["text"][path].append((score, n, snippet(line, pos or 0), line_date(line, fdate), why))
    return res


# ---------------------------------------------------------------- report

def fmt_ranges(ranges, cap):
    seen, out = set(), []
    for a, b, path, n, d in sorted(ranges, key=lambda r: r[4], reverse=True):
        if (a, b) in seen:
            continue
        seen.add((a, b))
        out.append((f"{a}-{b}" if a != b else f"{a}") + f" ({path}:{n}, {d})")
    if cap and len(out) > cap:
        return out[:cap] + [f"... and {len(out) - cap} more"]
    return out


def coverage_group(text):
    """The source a Coverage: line is about: its identifier, or the first words of its first field."""
    first = text.split("|")[0]
    ids = ids_in_text(first)
    if ids:
        return key_label(min(ids, key=lambda x: x[1])[0])
    words = re.findall(r"[A-Za-z][A-Za-z0-9.'-]*", first)
    if words:
        return " ".join(words[:3])
    fields = text.split("|")
    if len(fields) > 1 and re.fullmatch(r"\s*\d{7,}\b.*", first):      # a page or image number: name the title after it
        words = re.findall(r"[A-Za-z][A-Za-z.'-]*", fields[1])
        if words:
            return " ".join(words[:2])
    return first.strip()[:30] or "(no source named)"


def coverage_lines(res, cap, width=320):
    """The Coverage section: lines naming the people first, then the rest of their dossiers' lines."""
    seen, cov = {}, []
    for c in sorted(res["coverage"], key=lambda c: (not c[4], c[3]), reverse=False):
        norm = re.sub(r"[\s`*]+", " ", c[2]).strip().lower()
        if norm not in seen:                       # the same line copied into a second dossier or the log
            seen[norm] = True
            cov.append(c)
    named = [c for c in cov if c[4]]
    other = [c for c in cov if not c[4]]
    out = [f"Coverage ({len(named)} lines that name these people or records, {len(other)} more in dossiers about them): "
           "each is a search already made, with its scope and result. Do not repeat one unless the brief says why."]
    shown = 0
    for title, rows in (("", named), ("  Other Coverage: lines in dossiers about these people", other)):
        if not rows:
            continue
        if title:
            out.append(title)
        groups = defaultdict(list)
        for c in rows:
            groups[coverage_group(c[2])].append(c)
        for g in sorted(groups, key=str.lower):
            if cap and shown >= cap:
                break
            out.append(f"  {g} ({len(groups[g])})")
            for path, n, text, d, _ in sorted(groups[g], key=lambda c: c[3], reverse=True):
                if cap and shown >= cap:
                    break
                out.append(f"    {text if len(text) <= width else text[:width] + '...'}  ({path}:{n})")
                shown += 1
    if cap and len(cov) > shown:
        out.append(f"  ... and {len(cov) - shown} more Coverage: lines (--coverage prints them all)")
    return out


def report(q, res, people, caps):
    out = []
    say = out.append
    say("Query: " + q["label"])
    if q["names"]:
        say("  names searched: " + ", ".join(q["names"]))
    if q.get("wordlike"):
        say("  also ordinary words, so matched only after a given name or in a file name: " + ", ".join(sorted(q["wordlike"])))
    if q["sounds"]:
        say("  sound-alikes found in the corpus (Koelner Phonetik; check each): " + ", ".join(q["sounds"]))
    if q["place_keys"]:
        pk = [key_label(k) for k in q["place_keys"]]
        cap = caps["keys"]
        say(f"  identifiers tied to {', '.join(q['places'])}: " + ", ".join(pk[:cap]) +
            (f" ... and {len(pk) - cap} more (--full)" if cap and len(pk) > cap else ""))

    saved = sorted(res["saved"], key=lambda s: (not s[3], s[4]), reverse=False)
    say("")
    say(f"Saved images ({len(saved)}, crops not listed): do not fetch these again unless the brief says re-read")
    groups = defaultdict(list)
    for p, k, img, by_key, d in saved:
        groups[k].append((img, p))
    lines = []
    for k in sorted(groups, key=lambda k: (k is None, key_label(k) if k else "")):
        items = sorted(groups[k], key=lambda x: (x[0] is None, x[0] or 0))
        if k:
            imgs = sorted({i for i, _ in items if i is not None})
            lines.append(f"  {key_label(k)}: images {', '.join(map(str, imgs)) or '?'} ({len(items)} files)")
            for _, p in items[: caps["files_per_key"]]:
                lines.append(f"    {p}")
            if caps["files_per_key"] and len(items) > caps["files_per_key"]:
                lines.append(f"    ... and {len(items) - caps['files_per_key']} more files")
        else:
            for _, p in items:
                lines.append(f"  {p}")
    cap = caps["saved"]
    out.extend(lines[:cap] if cap else lines)
    if cap and len(lines) > cap:
        say(f"  ... and {len(lines) - cap} more lines (--full)")

    if res["sounds"]:
        say("")
        say("Sound-alike spellings: where each appears (newest first). Add real variants to surname_variants in project.json")
        for word, occ in sorted(res["sounds"].items(), key=lambda kv: -len(kv[1])):
            occ = sorted(occ, reverse=True)
            say(f"  {word} ({len(occ)} lines)")
            for d, path, n, snip in occ[: caps["lines_per_file"] or None]:
                say(f"    {path}:{n}: {snip}")

    ss = res["saved_sound"]
    if ss:
        say("")
        say(f"Saved images under a sound-alike spelling ({len(ss)}): check whether each is the same family")
        cap = caps["saved"] // 2
        for p in ss[:cap] if cap else ss:
            say(f"  {p}")
        if cap and len(ss) > cap:
            say(f"  ... and {len(ss) - cap} more (--full)")

    say("")
    out.extend(coverage_lines(res, caps["coverage"]))

    regs = {k: v for k, v in res["registers"].items() if v["mentions"]}
    say("")
    say(f"Registers ({len(regs)}): each --key, and each register named on a line about these people, "
        "with the image or page ranges written next to it and its Coverage: lines")
    ordered = sorted(regs, key=lambda k: (k not in q["keys"], -regs[k]["mentions"]))
    cap = caps["registers"]
    for k in ordered[:cap] if cap else ordered:
        v = regs[k]
        say(f"  {key_label(k)}: {v['mentions']} lines")
        for c in v["coverage"]:
            say(f"    {c[2]}  ({c[0]}:{c[1]})")
        for r in fmt_ranges(v["ranges"], caps["ranges"]):
            say("    range " + r)
    if cap and len(ordered) > cap:
        say(f"  ... and {len(ordered) - cap} more identifiers (--full)")

    say("")
    files = res["text"]
    ranked = sorted(files, key=lambda f: (max(h[0] for h in files[f]), max(h[3] for h in files[f]), len(files[f])), reverse=True)
    total = sum(len(v) for v in files.values())
    say(f"Text ({total} lines in {len(ranked)} files), best first")
    fcap, lcap = caps["text_files"], caps["lines_per_file"]
    for f in ranked[:fcap] if fcap else ranked:
        hits = sorted(files[f], key=lambda h: (h[0], h[3], -h[1]), reverse=True)
        say(f"  {f} ({len(hits)} lines)")
        for score, n, snip, d, why in hits[:lcap] if lcap else hits:
            say(f"    {n}: {snip}")
        if lcap and len(hits) > lcap:
            say(f"    ... and {len(hits) - lcap} more lines in this file")
    if fcap and len(ranked) > fcap:
        rest = ranked[fcap:]
        say(f"  ... and {len(rest)} more files: " + ", ".join(f"{f} ({len(files[f])})" for f in rest[: caps["rest_names"]]) +
            (f" ... (--full)" if caps["rest_names"] and len(rest) > caps["rest_names"] else ""))

    if people:
        say("")
        say("Tree: files already cited by the people given")
        for pid, rec in people.items():
            cf = cited_files(rec)
            say(f"  {pid} {(rec['lines'][1][1][7:] if len(rec['lines']) > 1 else '').strip()}: {len(cf)} files")
            cap = caps["cited"]
            for p in cf[:cap] if cap else cf:
                say(f"    {p}")
            if cap and len(cf) > cap:
                say(f"    ... and {len(cf) - cap} more (--full)")
    return out


CAPS = {"default": dict(keys=15, saved=60, files_per_key=4, registers=12, ranges=6, text_files=25, lines_per_file=3,
                        rest_names=40, cited=25, coverage=60),
        "brief": dict(keys=10, saved=40, files_per_key=3, registers=8, ranges=5, text_files=15, lines_per_file=2,
                      rest_names=25, cited=15, coverage=30),
        "full": dict(keys=0, saved=0, files_per_key=0, registers=0, ranges=0, text_files=0, lines_per_file=0,
                     rest_names=0, cited=0, coverage=0)}


# ---------------------------------------------------------------- stale lists

def stale(corpus, image_list):
    """Open lists (failed retrievals, open task rows) that name an image already saved."""
    saved = defaultdict(list)
    for p in image_list:
        for k, img in keys_in_filename(os.path.basename(p)):
            if img is not None:
                saved[(k, img)].append(p)
    out = []
    for path, lines, _c, _f in corpus:
        if path not in ("open-questions.md", "tasks.md"):
            continue
        section = ""
        for n, line in enumerate(lines, 1):
            if line.startswith("#"):
                section = line
            if path == "open-questions.md" and "retry" not in section.lower():
                continue
            if path == "tasks.md" and (not line.startswith("|") or re.search(r"(?i)\|\s*done\b", line)):
                continue
            found = sorted(ids_in_text(line), key=lambda x: x[1])
            for i, (k, pos) in enumerate(found):
                end = found[i + 1][1] if i + 1 < len(found) else pos + 160
                tail = line[pos:min(end, pos + 160)]
                for r in RANGE_RE.finditer(tail):
                    lo = int(r.group(1))
                    hi = int(r.group(2)) if r.group(2) else lo
                    if hi < lo or hi - lo > 300:
                        break
                    have = [img for img in range(lo, hi + 1) if (k, img) in saved]
                    if have:
                        span = f"image {lo}" if lo == hi else f"images {lo}-{hi}"
                        first = saved[(k, have[0])][0]
                        note = (f"{path}:{n} lists {key_label(k)} {span} as open, but {len(have)} of {hi - lo + 1} "
                                f"are saved (first: {first}). Update the line, or say why it stays open.")
                        if note not in out:
                            out.append(note)
                    break
    return out


# ---------------------------------------------------------------- brief check

def check_brief(text, today=None):
    """Problems that should stop a retrieval brief from being sent; [] when it may go."""
    today = today or date.today()
    m = BLOCK_RE.search(text)
    if not m:
        return ["the brief has no 'Prior work (tools/prior_work.py, <date>): <query>' block. Run "
                "python3 tools/prior_work.py --person <ID> ... --brief-block and paste its output into the brief."]
    problems = []
    try:
        d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        if today - d > timedelta(days=1):
            problems.append(f"the Prior work block is dated {d}; run tools/prior_work.py again, since later work may have changed the answer.")
    except ValueError:
        problems.append(f"the Prior work block's date {m.group(1)!r} is not a date.")
    query = m.group(2)
    block_start = m.start()
    named = set(BRIEF_ID_RE.findall(text[:block_start])) | set(BRIEF_ID_RE.findall(text[_block_end(text, m):]))
    missing = sorted(i for i in named if i not in query)
    if missing:
        problems.append("the brief names " + ", ".join(missing) + " but the Prior work query did not include them; "
                        "add --person for each and run it again.")
    if not named and "--key" not in query:
        problems.append("the brief names no person by ID (@I...@) and the Prior work query has no --key; name the "
                        "people on line 1 of the brief, or give the record identifier with --key.")
    return problems


def _block_end(text, m):
    end = text.find("\nEnd of prior work.", m.end())
    return end if end != -1 else len(text)


# ---------------------------------------------------------------- plan check

def is_plan_name(path):
    base = os.path.basename(path)
    return base.lower().endswith(".md") and bool(PLAN_NAME_RE.search(os.path.splitext(base)[0]))


def check_plan_stamp(text):
    """Problems with a plan's 'Prior work checked' line; [] when the plan carries a good one."""
    named = set(BRIEF_ID_RE.findall(text))
    stamps = PLAN_STAMP_RE.findall(text)
    if not stamps:
        return ["the plan has no 'Prior work checked (tools/prior_work.py --check-plan, <date>): <IDs>' line. Run "
                "python3 tools/prior_work.py --check-plan <file>, correct the plan against what it prints, "
                "then add the line it gives."]
    covered = set()
    for _, ids in stamps:
        covered |= set(BRIEF_ID_RE.findall(ids))
    missing = sorted(named - covered)
    if missing:
        return ["the plan names " + ", ".join(missing) + ", added since its 'Prior work checked' line was written; "
                "run --check-plan again and replace the line."]
    return []


def plan_keys(text):
    """Identifiers a plan names, each with the plan lines and any image range written after it."""
    found = {}
    for n, line in enumerate(text.splitlines(), 1):
        if PLAN_STAMP_RE.search(line):
            continue
        hits = sorted(ids_in_text(line), key=lambda x: x[1])
        for i, (k, pos) in enumerate(hits):
            if k[0] not in ("dgs", "film", "archion", "ancestry"):
                continue
            end = hits[i + 1][1] if i + 1 < len(hits) else pos + 120
            rng = None
            m = RANGE_RE.search(line[pos:min(end, pos + 120)])
            if m:
                a = int(m.group(1))
                rng = (a, int(m.group(2)) if m.group(2) else a)
            e = found.setdefault(k, {"lines": [], "ranges": []})
            if n not in e["lines"]:
                e["lines"].append(n)
            if rng and rng not in e["ranges"]:
                e["ranges"].append(rng)
    return found


def check_plan(path, corpus, image_list):
    """What the project already holds for each thing a plan mentions. Returns (lines to print, problems)."""
    if not os.path.isabs(path) and not os.path.exists(path) and os.path.exists(os.path.join(PROJECT, path)):
        path = os.path.join(PROJECT, path)
    text = open(path, encoding="utf-8").read()
    relpath = os.path.relpath(os.path.realpath(path), os.path.realpath(PROJECT))
    corpus = [c for c in corpus if c[0] != relpath]      # the plan is not earlier work on itself
    plan_lines = text.splitlines()
    out = []
    say = out.append

    import person
    known = person.load()
    ids = sorted(set(BRIEF_ID_RE.findall(text)), key=lambda i: int(i[2:-1]))
    unknown = [i for i in ids if i not in known]
    ids = [i for i in ids if i in known]
    keys = plan_keys(text)

    say(f"Plan check: {relpath}")
    if unknown:
        say("  not in the tree, so not searched: " + ", ".join(unknown))
    problems = []
    if not ids and not keys:
        problems.append("the plan names no person by ID (@I...@) and no record identifier, so there is nothing to check "
                        "it against; name the people the plan is about by ID in its first lines.")
        return out, problems

    a = argparse.Namespace(person=ids, surname=[], place=[], key=[key_label(k).replace(" ", "").replace("collection", "")
                                                                  for k in keys], year=None, no_sound=False)
    q, people = build_query(a, corpus, image_list)
    res = search(q, corpus, image_list)
    nre = name_regex(q["names"], q.get("wordlike", ()))
    for pid, rec in people.items():
        say(f"  {pid} {(rec['lines'][1][1][7:] if len(rec['lines']) > 1 else '').strip()}")
    if q["names"]:
        say("  names searched: " + ", ".join(q["names"]))
    if q["sounds"]:
        say("  sound-alikes in the corpus (not searched below; check each): " + ", ".join(q["sounds"]))

    # 1. identifiers
    say("")
    say(f"1. Identifiers the plan names ({len(keys)}): what is already saved or recorded as read")
    by_key = defaultdict(list)
    for p in image_list:
        base = os.path.basename(p)
        if re.search(r"(?i)-crop\b|-crop-", base):
            continue
        for k, img in keys_in_filename(base):
            by_key[k].append((img, p))
    for k, e in keys.items():
        reg = res["registers"].get(k, {"mentions": 0, "ranges": [], "coverage": []})
        saved = sorted(by_key.get(k, []), key=lambda x: (x[0] is None, x[0] or 0))
        imgs = sorted({i for i, _ in saved if i is not None})
        asked = ", ".join(f"{a}-{b}" if a != b else str(a) for a, b in e["ranges"])
        say(f"  {key_label(k)} (plan line{'s' if len(e['lines']) > 1 else ''} {', '.join(map(str, e['lines'][:6]))}"
            + (f"; the plan asks for images {asked}" if asked else "") + f"): {len(saved)} saved images"
            + (f" ({', '.join(map(str, imgs[:20]))}{' ...' if len(imgs) > 20 else ''})" if imgs else "")
            + f", {len(reg['coverage'])} Coverage: lines, {reg['mentions']} lines in all")
        for a_, b_ in e["ranges"]:
            have = [i for i in imgs if a_ <= i <= b_]
            if have:
                say(f"    ALREADY SAVED in the range the plan asks for: images {', '.join(map(str, have[:20]))}")
        ours = lambda c: bool(nre and nre.search(fold_case(c[2])))      # lines naming these people first
        for c in sorted(reg["coverage"], key=lambda c: (ours(c), c[3]), reverse=True)[:8]:
            say(f"    {c[2][:320]}  ({c[0]}:{c[1]})")
        if len(reg["coverage"]) > 8:
            say(f"    ... and {len(reg['coverage']) - 8} more Coverage: lines (--key {key_label(k).replace(' ', '')})")
        for r in fmt_ranges(reg["ranges"], 5):
            say("    range " + r)
    if not keys:
        say("  none")

    # 2. books and volumes
    people_saved = [p for p, *_ in res["saved"]]
    text_hits = [(f, n, snip, d) for f, hits in res["text"].items() for _, n, snip, d, _ in hits]
    books = {}
    for n, line in enumerate(plan_lines, 1):
        for m in BOOK_RE.finditer(line):
            books.setdefault((m.group(1), m.group(2)), []).append(n)
    say("")
    say(f"2. Books and volumes the plan names ({len(books)}): saved files and logged lines about these people "
        "that name a book of the same number. The same number in another county or series is another book, so read the file names.")
    quiet = 0
    for (vol, page), lns in books.items():
        fre = re.compile(rf"(?i)(?:Bk|Book|Vol|Band|Liber)[-_. ]?0*{re.escape(vol)}(?![A-Za-z0-9])")
        tre = re.compile(rf"(?:[Bb]ook|Bk\.?|[Vv]ol\.?|[Vv]olume|[Bb]and|[Ll]iber)\s+0*{re.escape(vol)}(?![A-Za-z0-9])"
                         + (rf"|(?<![\d/]){re.escape(vol)}/{page}(?!\d)" if page and vol.isdigit() else ""))
        files = [p for p in people_saved if fre.search(os.path.basename(p))]
        if page:
            exact = [p for p in files if re.search(rf"(?i)(?:p|pp|page)[-_. ]?0*{page}(?!\d)", os.path.basename(p))]
            files = exact + [p for p in files if p not in exact]
        hits = sorted((h for h in text_hits if tre.search(h[2])), key=lambda h: h[3], reverse=True)
        if not files and not hits:
            quiet += 1
            continue
        say(f"  Book {vol}" + (f" p. {page}" if page else "") + f" (plan line{'s' if len(lns) > 1 else ''} "
            f"{', '.join(map(str, lns[:6]))}): {len(files)} saved files, {len(hits)} logged lines")
        for p in files[:4]:
            say(f"    saved: {p}")
        if len(files) > 4:
            say(f"    ... and {len(files) - 4} more saved files")
        for f, n, snip, d in hits[:3]:
            say(f"    {f}:{n}: {snip}")
        if len(hits) > 3:
            say(f"    ... and {len(hits) - 3} more lines")
    if quiet:
        say(f"  {quiet} other book references: nothing saved or logged for these people under that book")

    # 3. years
    prose = re.sub(r"(?:sources|scratch)/\S+", " ", text)          # years inside file names are not the plan's own
    years = sorted({int(y) for y in re.findall(r"(?<!\d)(1[5-9]\d\d)(?!\d)", prose)})
    by_year = defaultdict(list)
    for p in people_saved:
        m = re.match(r"(1[5-9]\d\d)", os.path.basename(p))
        if m:
            by_year[int(m.group(1))].append(p)
    hit_years = [y for y in years if by_year.get(y)]
    say("")
    say(f"3. Years the plan names ({len(years)}): files already saved for these people under {len(hit_years)} of them. "
        "A record the plan asks for may be among them.")
    for y in hit_years:
        fs = sorted(by_year[y])
        say(f"  {y} ({len(fs)} files)")
        for p in fs[:5]:
            say(f"    {p}")
        if len(fs) > 5:
            say(f"    ... and {len(fs) - 5} more")

    # 4. the plan's own claims
    claims = [(n, l.strip()) for n, l in enumerate(plan_lines, 1) if OPEN_CLAIM_RE.search(l) and not PLAN_STAMP_RE.search(l)]
    say("")
    say(f"4. Lines of the plan that say something is not yet done ({len(claims)}): check each against parts 1 to 3 and 5; "
        "a statement of this kind made from memory is the usual way finished work is planned again")
    for n, l in claims:
        m = OPEN_CLAIM_RE.search(l)
        say(f"  {n}: {snippet(l, m.start(), 240)}")

    # 5. every Coverage line
    say("")
    say("5. " + "\n".join(coverage_lines(res, 0)))

    # 6. dossiers and logs that hold the most lines about these people
    files = res["text"]
    ranked = sorted(files, key=lambda f: (len(files[f]), max(h[3] for h in files[f])), reverse=True)
    say("")
    say(f"6. Files with the most lines about these people ({sum(len(v) for v in files.values())} lines in {len(ranked)} files): "
        "a worker report with no Coverage: lines is found only here, so open the ones that bear on the plan")
    for f in ranked[:40]:
        say(f"  {f} ({len(files[f])} lines, newest {max(h[3] for h in files[f])})")
    if len(ranked) > 40:
        say(f"  ... and {len(ranked) - 40} more files (--person ... --full lists every line)")

    stamp = f"Prior work checked (tools/prior_work.py --check-plan, {date.today().isoformat()}): " + " ".join(ids or [key_label(k) for k in keys])
    problems = check_plan_stamp(text)
    say("")
    if problems:
        say("When the plan has been corrected against the lists above, add this line to it, with a sentence on what the check changed:")
        say("  " + stamp)
    else:
        say("The plan carries a 'Prior work checked' line that covers the people it names.")
    return out, problems


def plan_files():
    """Plan files written in the last two weeks: Markdown under the plan globs with 'plan' as a word in the name.
    project.json may set plan_globs, plan_days, and plans_checked_since (a date; older plans are left alone,
    for a project that had plans before it had this check)."""
    pats = cfg.CONFIG.get("plan_globs") or ["sources/*.md", "scratch/*/*.md"]
    days = int(cfg.CONFIG.get("plan_days", 14))
    cutoff = max((date.today() - timedelta(days=days)).isoformat(), str(cfg.CONFIG.get("plans_checked_since") or ""))
    out = []
    for pat in pats:
        for f in sorted(glob.glob(os.path.join(PROJECT, pat))):
            if is_plan_name(f) and file_date(rel(f)) >= cutoff and f not in out:
                out.append(f)
    return out


def check_plans():
    notes = []
    for f in plan_files():
        try:
            text = open(f, encoding="utf-8").read()
        except OSError:
            continue
        if check_plan_stamp(text):
            notes.append(f"{rel(f)} has no 'Prior work checked' line that covers the people it names; run "
                         f"python3 tools/prior_work.py --check-plan {rel(f)}")
    return notes


# ---------------------------------------------------------------- main

def build_query(a, corpus, image_list):
    people = tree_people(a.person)
    names = list(a.surname)
    for rec in people.values():
        for s in surnames_of(rec):
            if s not in names:
                names.append(s)
    names = expand_names(names)
    sounds = sound_alikes(names, corpus, image_list) if names and not a.no_sound else []
    keys = [parse_key(k) for k in a.key]
    pkeys = [k for k in place_keys(a.place, corpus, image_list) if k not in [(x[0], x[1]) for x in keys]] if a.place else []
    years = None
    if a.year:
        y = a.year.split("-")
        years = (int(y[0]), int(y[-1]))
    parts = []
    for flag, vals in (("--person", a.person), ("--surname", a.surname), ("--place", a.place), ("--key", a.key)):
        parts += [f"{flag} {v}" for v in vals]
    if a.year:
        parts.append(f"--year {a.year}")
    q = dict(ids=list(people), names=names, sounds=sounds, places=a.place, wordlike=word_like(names, corpus),
             keys=[(k[0], k[1]) for k in keys], key_ranges={(k[0], k[1]): k[2] for k in keys},
             place_keys=pkeys, years=years, label=" ".join(parts))
    return q, people


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--person", action="append", default=[], help="GEDCOM ID, e.g. @I565@ (repeatable)")
    ap.add_argument("--surname", action="append", default=[], help="surname or spelling (repeatable)")
    ap.add_argument("--place", action="append", default=[], help="place name (repeatable)")
    ap.add_argument("--key", action="append", default=[], help="record identifier, optionally :image or :from-to")
    ap.add_argument("--year", help="year or range, e.g. 1784-1795; ranks lines in range first")
    ap.add_argument("--full", action="store_true", help="print every hit")
    ap.add_argument("--brief-block", action="store_true", help="print the block to paste into a brief")
    ap.add_argument("--no-sound", action="store_true", help="skip the sound-alike search")
    ap.add_argument("--stale", action="store_true", help="list open items naming an image already saved")
    ap.add_argument("--check-brief", metavar="FILE", help="check a brief file as the hook does; exit 1 if it may not go")
    ap.add_argument("--coverage", action="store_true", help="print only the Coverage: lines, all of them")
    ap.add_argument("--check-plan", metavar="FILE", help="check a search plan against the earlier work; exit 1 until it "
                                                         "carries the 'Prior work checked' line")
    ap.add_argument("--check-plans", action="store_true", help="note recent plan files without a 'Prior work checked' line")
    a = ap.parse_args(argv)

    if a.check_brief:
        problems = check_brief(open(a.check_brief, encoding="utf-8").read())
        for p in problems:
            print("prior_work: " + p)
        return 1 if problems else 0

    if a.check_plans:
        notes = check_plans()
        for n in notes:
            print("NOTE plan: " + n)
        if not notes:
            print("prior_work --check-plans: every recent plan carries a 'Prior work checked' line.")
        return 0

    corpus = load_corpus()
    image_list = image_paths()
    if a.check_plan:
        lines, problems = check_plan(a.check_plan, corpus, image_list)
        print("\n".join(lines))
        for p in problems:
            print("prior_work: " + p)
        return 1 if problems else 0
    if a.stale:
        notes = stale(corpus, image_list)
        for n in notes:
            print("NOTE stale: " + n)
        if not notes:
            print("prior_work --stale: no open item names an image already saved.")
        return 0
    if not (a.person or a.surname or a.place or a.key):
        ap.error("give at least one --person, --surname, --place or --key")

    q, people = build_query(a, corpus, image_list)
    res = search(q, corpus, image_list)
    caps = CAPS["full" if a.full else "brief" if a.brief_block else "default"]
    if a.coverage:
        print("Query: " + q["label"])
        print("\n".join(coverage_lines(res, 0, width=2000)))
        return 0
    lines = report(q, res, people, caps)
    if a.brief_block:
        hits = len(res["saved"]) + sum(len(v) for v in res["text"].values())
        print(f"Prior work (tools/prior_work.py, {date.today().isoformat()}, {hits} hits): {q['label']}")
        print("Read this before starting. Do not fetch a saved image again or re-read a range listed here unless this brief says re-read.")
        print("\n".join(lines))
        print("End of prior work.")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
