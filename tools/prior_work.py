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
import json
import os
import re
import sqlite3
import sys
import unicodedata
import zlib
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
JUR_STOPWORDS = {
    "deed", "deeds", "will", "wills", "estate", "estates", "court", "orphans", "orphan",
    "division", "divisions", "record", "records", "index", "indexes", "minute", "minutes",
    "order", "orders", "register", "registers", "tax", "probate", "guardian", "guardians",
    "account", "accounts", "docket", "dockets", "abstract", "abstracts", "series", "item",
    "the", "and", "from", "into", "under", "see", "also", "in", "of", "for", "at", "on", "to",
    "county", "parish", "township", "district", "kreiskirchenamt", "kirchenbuch", "amtsgericht",
}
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


@lru_cache(maxsize=None)
def cross_skeletons(word):
    """Cross-linguistic surname skeletons catching clerk anglicizations and prefix/suffix shifts.

    Supplements Koelner Phonetik for migrant communities where German, French, Slavic, or Gaelic
    names shifted across languages (Drechsler/Trexler, Biehler/Peeler, Eckel/Agle/Eagle,
    Eddleman/Adleman, Ribelin/Reiblen/Robling, Kearney/Cairnie, Ketchey/Kitchey, Hodge/Hodges,
    Pool/Vanpool). Returns a frozenset of namespaced skeleton keys ('xs:...', 'stem:...').
    """
    raw = re.sub("[^a-z]", "", fold(word))
    if len(raw) < 3:
        return frozenset()
    out = set()
    stems = [raw]
    for pref in ("vander", "van", "von", "mac", "mc"):
        if raw.startswith(pref) and len(raw) - len(pref) >= 4:
            stem = raw[len(pref):]
            stems.append(stem)
            out.add("stem:" + stem.rstrip("e"))
    if len(raw) >= 4 and raw in ("pool", "poole", "pohl"):
        out.add("stem:pool")

    for w in stems:
        s = w
        # Normalize initial consonant/vowel clusters that commonly cross initial-letter boundaries
        if s.startswith(("pf", "ph", "v")):
            s = "f" + s[2 if s.startswith(("pf", "ph")) else 1:]
        elif s.startswith(("dr", "thr")):
            s = "tr" + s[3 if s.startswith("thr") else 2:]
        elif s.startswith("qu"):
            s = "k" + s[2:]
        elif s.startswith("c") and len(s) > 1 and s[1] in "aoulr":
            s = "k" + s[1:]
        elif re.match(r"^(?:ea|ae|ai|ei|ey|a|e)(?:ck|k|g|dd?l|tl)", s):
            s = "e" + re.sub(r"^(?:ea|ae|ai|ei|ey|a|e)", "", s, count=1)

        # Normalize diminutive/participial endings (-ling/-lin/-len/-lein -> ln)
        s = re.sub(r"l(?:ing|ein|in|en)$", "ln", s)

        # Multi-character internal replacements before single-letter mapping
        for pat, rep in (
            ("sch", "Q"), ("tsch", "Q"), ("tch", "Q"), ("cz", "Q"), ("sz", "Q"), ("sh", "Q"),
            ("chs", "X"), ("cks", "X"), ("ks", "X"), ("gs", "X"), ("x", "X"),
            ("dg", "J"), ("dj", "J"),
            ("pf", "F"), ("ph", "F"),
            ("dt", "T"), ("th", "T"),
            ("ck", "K"), ("qu", "K"),
        ):
            s = s.replace(pat, rep)

        skel = []
        for idx, ch in enumerate(s):
            if ch in "QXJFTK":
                code = ch
            elif idx == 0 and ch in "aeiouy":
                code = "E" if ch in "ae" else ch.upper()
            elif idx == 0 and ch == "w":
                code = "W"
            elif idx == 0 and ch == "h":
                code = "H"
            elif ch in "aeiouyhw":
                continue
            elif ch in "bp":
                code = "P"
            elif ch in "dt":
                code = "T"
            elif ch in "fv":
                code = "F"
            elif ch in "gkq":
                code = "K"
            elif ch == "c":
                nxt = s[idx + 1] if idx + 1 < len(s) else ""
                code = "S" if nxt in "eiy" else "K"
            elif ch in "sz":
                code = "S"
            elif ch == "j":
                code = "J"
            elif ch == "l":
                code = "L"
            elif ch == "m":
                code = "M"
            elif ch == "n":
                code = "N"
            elif ch == "r":
                code = "R"
            else:
                continue
            if not skel or skel[-1] != code:
                skel.append(code)
        sk = "".join(skel).replace("X", "KS").replace("Q", "SH")
        if len(sk) >= 3 or (len(sk) == 2 and sk[0] in ("E", "H") and sk[1] in ("J", "S", "K") and len(w) >= 4):
            out.add("xs:" + sk)
            # Patronimic/plural final -s (e.g. Hodge/Hodges, Voelker/Voelkers)
            if len(w) >= 5 and sk.endswith("S") and not sk.endswith("KS") and len(sk) >= 3:
                trimmed = sk[:-1]
                if len(trimmed) >= 3 or trimmed == "HJ":
                    out.add("xs:" + trimmed)
    return frozenset(out)


# ---------------------------------------------------------------- identifiers

def norm_num(n):
    return n.lstrip("0") or "0"


def parse_key(text):
    """'DGS007654321:671-683' -> ('dgs', '7654321', (671, 683)). Bare 6 digits is an Archion viewer."""
    text = text.strip()
    rng = None
    lower = text.lower()
    if not lower.startswith("ark:"):
        m = re.match(r"(.*?):(\d+)(?:-(\d+))?$", text)
        if m and not re.match(r"(?i)^(gallica|matricula|nli|szukaj|cote|findagrave)$", m.group(1).strip()):
            text, a, b = m.group(1), int(m.group(2)), int(m.group(3) or m.group(2))
            rng = (a, b)
    t = text.strip()
    compact = t.replace(" ", "")
    for kind, pat in (
        ("dgs", r"(?i)dgs0*(\d{6,9})$"),
        ("film", r"(?i)film0*(\d{5,9})$"),
        ("archion", r"(?i)(?:archion-?)?(\d{6})$"),
        ("ancestry", r"(?i)(?:ancestry|collection|dbid)-?(\d{3,5})$"),
        ("gallica", r"(?i)(?:gallica:)?(bpt6k[a-z0-9]+)$"),
        ("nli", r"(?i)(?:nli:)?(vtls\d+|0*\d{4,5})$"),
        ("findagrave", r"(?i)(?:findagrave:|fag-?|memorial-?)(\d{4,11})$"),
    ):
        if kind == "nli" and not compact.lower().startswith(("nli:", "vtls")):
            continue
        m = re.match(pat, compact)
        if m:
            val = m.group(1)
            if kind in ("dgs", "film", "ancestry", "findagrave"):
                val = norm_num(val)
            elif kind == "gallica":
                val = val.lower()
            return (kind, val, rng)
    if compact.lower().startswith("ark:"):
        return ("ark", compact, rng)
    m = re.match(r"(?i)matricula:([A-Za-z0-9_./-]+)$", compact)
    if m:
        return ("matricula", m.group(1).lower(), rng)
    m = re.match(r"(?i)(?:szukaj:)?(\d{1,3}/\d+/0/[0-9._-]+/\d+)$", compact)
    if m:
        return ("szukaj", m.group(1), rng)
    m = re.match(r"(?i)(?:cote:)?([1-9]\s*(?:E|Q|Mi|MI)\s*[A-Za-z0-9_./-]+)$", t)
    if m and (t.lower().startswith("cote:") or re.match(r"(?i)^[1-9]\s*(?:E|Q|Mi)\b", t)):
        return ("cote", re.sub(r"\s+", "", m.group(1)).upper(), rng)
    m = re.match(r"0*(\d{7,9})$", compact)
    if m:
        return ("dgs", norm_num(m.group(1)), rng)
    raise SystemExit(
        f"prior_work: cannot read the identifier {text!r}; write it like DGS007654321, film1234567, "
        "123457 (Archion), Ancestry9061, bpt6k..., matricula:parish/book, vtls..., 53/.../..., cote:4E..., "
        "findagrave:123456 or ark:/..."
    )


def key_label(k):
    kind, num = k[0], k[1]
    labels = {
        "dgs": f"DGS {num.zfill(9)}",
        "film": f"film {num}",
        "archion": f"Archion {num}",
        "ancestry": f"Ancestry collection {num}",
        "ark": num,
        "gallica": f"Gallica {num}",
        "matricula": f"Matricula {num}",
        "nli": f"NLI {num}",
        "szukaj": f"Szukajwarchiwach {num}",
        "cote": f"cote {num}",
        "findagrave": f"Find a Grave {num}",
    }
    return labels.get(kind, f"{kind} {num}")


def key_regex(k):
    kind, num = k[0], k[1]
    if kind in ("dgs", "film"):
        return re.compile(rf"(?<!\d)0*{re.escape(num)}(?!\d)")
    if kind == "archion":
        return re.compile(rf"(?<!\d){re.escape(num)}(?!\d)")
    if kind == "ancestry":
        return re.compile(rf"(?i)(?:ancestry[- ]?(?:collection )?|collection |dbid=|coll\. ?){re.escape(num)}(?!\d)")
    if kind == "gallica":
        return re.compile(rf"(?i){re.escape(num)}")
    if kind == "findagrave":
        return re.compile(rf"(?i)(?:find ?a ?grave|memorial|fag)[- #:]*{re.escape(num)}(?!\d)")
    if kind == "cote":
        # Match '4E128' or '4 E 128'
        m = re.match(r"^(\d+)([A-Z]+)(.*)$", num)
        if m:
            return re.compile(rf"(?i)\b{m.group(1)}\s*{m.group(2)}\s*{re.escape(m.group(3))}\b")
    return re.compile(re.escape(num), re.I)


def keys_in_filename(name):
    """Identifiers and image numbers in a sources/ file name."""
    out = []
    m = re.search(r"(?i)DGS0*(\d{6,9})", name)
    if m:
        img = re.search(r"(?i)img0*(\d+)", name[m.end():]) or re.search(r"(?i)img0*(\d+)", name)
        out.append((("dgs", norm_num(m.group(1))), int(img.group(1)) if img else None))
    m = re.search(r"(?i)film0*(\d{5,9})", name)
    if m:
        img = re.search(r"(?i)img0*(\d+)", name)
        out.append((("film", norm_num(m.group(1))), int(img.group(1)) if img else None))
    m = re.search(r"(?i)(?:Archion-)(\d{6})|(?<!\d)(\d{6})-(?:Bild|spread)|Bild\d+-(\d{6})(?!\d)", name)
    if m:
        img = re.search(r"(?i)Bild0*(\d+)", name)
        out.append((("archion", m.group(1) or m.group(2) or m.group(3)), int(img.group(1)) if img else None))
    m = re.search(r"(?i)Ancestry-?(\d{3,5})(?!\d)", name)
    if m:
        img = re.search(r"(?i)img0*(\d{5,9})[-_]0*(\d+)", name)
        if img:
            out.append((("ancestry", norm_num(m.group(1))), int(img.group(2))))
            out.append((("film", norm_num(img.group(1))), int(img.group(2))))
        else:
            img2 = re.search(r"(?i)(?:img|rec|p)0*(\d+)", name[m.end():])
            out.append((("ancestry", norm_num(m.group(1))), int(img2.group(1)) if img2 else None))
    else:
        img_film = re.search(r"(?i)img0*(\d{7,9})[-_]0*(\d+)", name)
        if img_film:
            out.append((("film", norm_num(img_film.group(1))), int(img_film.group(2))))
    m = re.search(r"(?i)(bpt6k[a-z0-9]+)", name)
    if m:
        pg = re.search(r"(?i)(?:[-_](?:f|p|vue|img)0*(\d+))", name[m.end():])
        out.append((("gallica", m.group(1).lower()), int(pg.group(1)) if pg else None))
    m = re.search(r"(?i)(vtls\d+)", name)
    if m:
        pg = re.search(r"(?i)(?:img|p)0*(\d+)", name[m.end():])
        out.append((("nli", m.group(1).lower()), int(pg.group(1)) if pg else None))
    m = re.search(r"(?i)(?:FAG|memorial|findagrave)-?(\d{5,11})(?!\d)", name)
    if m:
        out.append((("findagrave", norm_num(m.group(1))), None))
    return out


TEXT_ID_PATTERNS = (
    ("dgs", re.compile(r"(?i)DGS[ #:]*0*(\d{6,9})")),
    ("film", re.compile(r"(?i)\bfilm[ #:]*0*(\d{5,9})")),
    ("archion", re.compile(r"(?i)Archion[- ,]*(?:viewer )?(\d{6})(?!\d)")),
    ("archion", re.compile(r"(?i)(?:viewer|Bestand) ?(\d{6})(?!\d)")),
    ("archion", re.compile(r"(?<![\d/])(\d{6})(?!\d)(?=,? Bild)")),
    ("archion?", re.compile(r"\((\d{6})\)")),
    ("ancestry", re.compile(r"(?i)(?:Ancestry[- ]?(?:collection)?|collection|dbid=)[ ]?(\d{3,5})(?!\d)")),
    ("gallica", re.compile(r"(?i)\b(bpt6k[a-z0-9]+)\b")),
    ("nli", re.compile(r"(?i)\b(vtls\d+)\b")),
    ("szukaj", re.compile(r"\b(\d{1,3}/\d+/0/[0-9._-]+/\d+)\b")),
    ("findagrave", re.compile(r"(?i)(?:Find a Grave(?: memorial)?|FAG)[ #:]*(\d{5,11})(?!\d)")),
)

RANGE_RE = re.compile(r"(?i)\b(?:images?|imgs?|img|Bild(?:er)?|vues?|skan|pages?|pp?\.)\s*0*(\d{1,5})(?!\d)(?:\s*(?:-|–|to|and)\s*0*(\d{1,5})(?!\d))?")


def ids_in_text(text):
    out = []
    loose_ok = "archion" in text.lower() or "bild" in text.lower()
    for kind, pat in TEXT_ID_PATTERNS:
        if kind == "archion?":
            if not loose_ok:
                continue
            kind = "archion"
        for m in pat.finditer(text):
            val = m.group(1)
            if kind in ("dgs", "film", "ancestry", "findagrave"):
                val = norm_num(val)
            elif kind in ("gallica", "nli"):
                val = val.lower()
            out.append(((kind, val), m.start()))
    return out


def crosswalk_map(corpus=()):
    """Map each key (kind, num) to equivalent keys from project.json 'crosswalk' and 7-9 digit film<->DGS."""
    adj = defaultdict(set)
    for group in cfg.CONFIG.get("crosswalk") or []:
        parsed = []
        for item in group:
            try:
                pk = parse_key(str(item))
                parsed.append((pk[0], pk[1]))
            except SystemExit:
                continue
        for a in parsed:
            for b in parsed:
                if a != b:
                    adj[a].add(b)
    # Auto-discover explicit pairings in sources-index.md table rows where one DGS and one film/Ancestry appear.
    for path, lines, _c, _f in corpus:
        if path != "sources-index.md":
            continue
        for line in lines:
            if not line.startswith("|"):
                continue
            found = list({k for k, _ in ids_in_text(line)})
            dgs_keys = [k for k in found if k[0] == "dgs"]
            film_keys = [k for k in found if k[0] == "film"]
            if len(dgs_keys) == 1 and len(film_keys) == 1:
                adj[dgs_keys[0]].add(film_keys[0])
                adj[film_keys[0]].add(dgs_keys[0])
    return adj


def expand_crosswalk(keys, key_ranges, corpus=()):
    """Expand keys with crosswalk equivalents and automatic 7-9 digit DGS<->film pairs."""
    adj = crosswalk_map(corpus)
    out_keys = list(keys)
    out_ranges = dict(key_ranges)
    added = []
    queue = list(keys)
    seen = set(keys)
    while queue:
        k = queue.pop(0)
        equivs = set(adj.get(k, ()))
        if k[0] in ("dgs", "film") and 7 <= len(k[1]) <= 9 and k[1].isdigit():
            other = ("film" if k[0] == "dgs" else "dgs", k[1])
            equivs.add(other)
        for eq in sorted(equivs):
            if eq not in seen:
                seen.add(eq)
                out_keys.append(eq)
                added.append((k, eq))
                if k in out_ranges and eq not in out_ranges and eq[0] in ("dgs", "film"):
                    out_ranges[eq] = out_ranges[k]
                queue.append(eq)
    return out_keys, out_ranges, added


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


def _unquoted_words(lines):
    """Count capitalized words outside quoted Prior work blocks, for fast sound-alike lookup."""
    counts = Counter()
    quoted = False
    for line in lines:
        if quoted:
            if line.startswith("End of prior work."):
                quoted = False
            continue
        if BLOCK_RE.match(line):
            quoted = True
            continue
        counts.update(WORD_RE.findall(line))
    return counts


def _cache_db_path():
    return os.path.join(PROJECT, "scratch", "prior_work.sqlite")


def load_corpus(rebuild_cache=False):
    files = corpus_files()
    use_cache = len(files) >= 40 or os.environ.get("PRIOR_WORK_CACHE") == "1"
    if not use_cache:
        out = []
        for f in files:
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines()
                cased = [fold_case(l) for l in lines]
                out.append((rel(f), lines, cased, [c.lower() for c in cased]))
            except OSError:
                continue
        return out

    db_path = _cache_db_path()
    conn = None
    cached_rows = {}
    try:
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=5.0)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS file_cache ("
            "relpath TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER, "
            "raw_z BLOB, cased_z BLOB, words_json TEXT)"
        )
        if rebuild_cache:
            conn.execute("DELETE FROM file_cache")
        else:
            for rpath, mtime_ns, size, raw_z, cased_z, words_json in conn.execute(
                "SELECT relpath, mtime_ns, size, raw_z, cased_z, words_json FROM file_cache"
            ):
                cached_rows[rpath] = (mtime_ns, size, raw_z, cased_z, words_json)
    except sqlite3.Error:
        conn = None

    out = []
    word_totals = Counter()
    updates = []
    live_paths = set()
    for f in files:
        rpath = rel(f)
        live_paths.add(rpath)
        try:
            st = os.stat(f)
        except OSError:
            continue
        hit = cached_rows.get(rpath)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            raw_text = zlib.decompress(hit[2]).decode("utf-8")
            cased_text = zlib.decompress(hit[3]).decode("utf-8")
            lines = raw_text.splitlines()
            cased = cased_text.splitlines()
            folded = cased_text.lower().splitlines()
            out.append((rpath, lines, cased, folded))
            if hit[4]:
                word_totals.update(json.loads(hit[4]))
            continue
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                raw_text = fh.read()
        except OSError:
            continue
        lines = raw_text.splitlines()
        cased = [fold_case(l) for l in lines]
        cased_text = "\n".join(cased)
        folded = cased_text.lower().splitlines()
        wcounts = _unquoted_words(lines)
        word_totals.update(wcounts)
        out.append((rpath, lines, cased, folded))
        if conn is not None:
            updates.append((
                rpath,
                st.st_mtime_ns,
                st.st_size,
                zlib.compress(raw_text.encode("utf-8"), 1),
                zlib.compress(cased_text.encode("utf-8"), 1),
                json.dumps(wcounts, separators=(",", ":")),
            ))

    if conn is not None:
        try:
            stale_paths = [p for p in cached_rows if p not in live_paths]
            if stale_paths:
                conn.executemany("DELETE FROM file_cache WHERE relpath = ?", [(p,) for p in stale_paths])
            if updates:
                conn.executemany(
                    "INSERT OR REPLACE INTO file_cache (relpath, mtime_ns, size, raw_z, cased_z, words_json) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    updates,
                )
            if stale_paths or updates or rebuild_cache:
                conn.commit()
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    load_corpus.last_word_totals = word_totals
    return out


load_corpus.last_word_totals = None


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
    xs_codes = set()
    for n in names:
        c = koelner(n)
        if len(c.lstrip("0")) >= 3:
            codes[c].add(_initial(n))
        xs_codes.update(cross_skeletons(n))
    if not codes and not xs_codes:
        return []
    counts = Counter()
    known = {fold(n) for n in names}
    cached_words = getattr(load_corpus, "last_word_totals", None)
    if cached_words:
        words = cached_words
    else:
        words = Counter()
        for _, lines, _c, _f in corpus:
            words.update(_unquoted_words(lines))
    # Track lowercase occurrences so cross-skeleton matches skip common dictionary words
    lower_words = Counter()
    for _, _l, _c, folded in corpus[:80]:
        for fl in folded:
            for lw in re.findall(r"[a-z]{3,}", fl):
                lower_words[lw] += 1

    def _matches(w):
        fw = fold(w)
        if fw in known:
            return False
        c = koelner(w)
        if c in codes and _initial(w) in codes[c]:
            return True
        if xs_codes and (cross_skeletons(w) & xs_codes):
            # Reject common English words that appear lowercase more often than capitalized
            if lower_words.get(fw, 0) > words.get(w, 0):
                return False
            return True
        return False

    for w, n in words.items():
        if _matches(w):
            counts[w] += n
    for p in image_list:
        for w in WORD_RE.findall(os.path.basename(p)):
            if _matches(w):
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
        sub = f[1:].lower()
        low = re.compile(rf"(?<![A-Za-z]){re.escape(f.lower())}s?(?![A-Za-z])")
        cap = re.compile(rf"(?<![A-Za-z]){re.escape(f[:1].upper() + f[1:])}s?(?![A-Za-z])")
        nl = nc = 0
        for _, _l, cased, folded in corpus:
            for c, fl in zip(cased, folded):
                if sub in fl:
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
                    if any(ch.isdigit() for ch in window):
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
    res = {"saved": [], "registers": defaultdict(lambda: {"mentions": 0, "ranges": [], "coverage": [], "snippets": []}),
           "text": defaultdict(list), "sounds": {}, "saved_sound": [], "coverage": []}
    nre = name_regex(q["names"], q.get("wordlike", ()))
    sre = name_regex(q["sounds"])
    n_subs = tuple(sorted({fold_case(t).lower()[:4] for t in q["names"] if len(t) >= 3}))
    s_subs = tuple(sorted({fold_case(t).lower()[:4] for t in q["sounds"] if len(t) >= 3}))
    idre = re.compile("|".join(re.escape(i) for i in q["ids"])) if q["ids"] else None
    id_subs = tuple(q["ids"])
    places = [fold(p) for p in q["places"]]
    target_key_set = set(q["keys"])
    target_kres = [(k, key_regex(k), k[1] if k[0] != "ark" else k[1][:12]) for k in q["keys"]]
    place_kres = [(k, key_regex(k), k[1] if k[0] != "ark" else k[1][:12])
                  for k in q["place_keys"][:40] if k not in target_key_set]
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
            m = nre.search(fc) if (nre and any(sub in fl for sub in n_subs)) else None
            if m:
                score += 2
                pos = m.start()
                why.append("name")
            elif sre and any(sub in fl for sub in s_subs):
                m = sre.search(fc)
                if m:
                    score += 1
                    pos = m.start()
                    why.append("sound-alike")
                    word = re.match(r"[A-Za-z]+", fc[m.start():]).group(0).lower()
                    res["sounds"].setdefault(word, []).append((line_date(line, fdate), path, n, snippet(line, m.start(), 200)))
            if idre and "@" in line and any(i in line for i in id_subs):
                m = idre.search(line)
                if m:
                    score += 3
                    pos = m.start() if pos is None else pos
                    why.append("id")
            key_hit = False
            active_kres = target_kres + place_kres if score > 0 else target_kres
            for k, kre, needle in active_kres:
                if needle not in line:
                    continue
                km = kre.search(line)
                if not km:
                    continue
                key_hit = True
                reg = res["registers"][k]
                reg["mentions"] += 1
                if COVERAGE_RE.match(line):
                    reg["coverage"].append((path, n, line.strip(), fdate))
                elif len(reg["snippets"]) < 6:
                    reg["snippets"].append((path, n, snippet(line, km.start(), 220), line_date(line, fdate)))
                tail = line[km.end():km.end() + 200]
                for r in RANGE_RE.finditer(tail):
                    a = int(r.group(1))
                    b = int(r.group(2)) if r.group(2) else a
                    reg["ranges"].append((a, b, path, n, line_date(line, fdate)))
                    break
                if k in target_key_set:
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


_FILM_OCR_SYNCED = False


def _film_ocr_cached(key):
    """Return sorted list of image numbers cached in scratch/film_ocr.sqlite for key, or []."""
    global _FILM_OCR_SYNCED
    db_path = os.path.join(PROJECT, "scratch", "film_ocr.sqlite")
    if not _FILM_OCR_SYNCED:
        _FILM_OCR_SYNCED = True
        try:
            import film_ocr
            film_ocr.sync_project(project_dir=PROJECT, db_path=db_path, force=False)
        except Exception:
            pass
    if not os.path.exists(db_path):
        return []
    kind, val = key[0], key[1]
    candidates = {f"{kind}:{val}"}
    if kind == "dgs":
        candidates.add(f"DGS{val.zfill(9)}")
        candidates.add(f"dgs:{val.lstrip('0') or '0'}")
    elif kind == "film":
        candidates.add(f"film{val}")
    elif kind == "archion":
        candidates.add(f"Archion{val}")
    elif kind == "ancestry":
        candidates.add(f"Ancestry{val}")
    try:
        conn = sqlite3.connect(db_path, timeout=2.0)
        try:
            ph = ",".join("?" for _ in candidates)
            rows = conn.execute(
                f"SELECT DISTINCT image_num FROM pages WHERE source_key IN ({ph}) AND image_num IS NOT NULL",
                tuple(candidates),
            ).fetchall()
            return sorted(int(r[0]) for r in rows if r[0] is not None)
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def _compact_int_spans(nums, max_spans=6):
    if not nums:
        return ""
    spans = []
    start = prev = nums[0]
    for x in nums[1:]:
        if x == prev + 1:
            prev = x
        else:
            spans.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = x
    spans.append(f"{start}-{prev}" if start != prev else str(start))
    if max_spans and len(spans) > max_spans:
        return ", ".join(spans[:max_spans]) + f" (+{len(spans) - max_spans} more)"
    return ", ".join(spans)


def matching_communities(people, places, keys):
    """Return configured communities from project.json matching queried people, places, or shared sources."""
    comms = cfg.CONFIG.get("communities") or []
    if not comms:
        return []
    q_places = {fold(p) for p in places if p}
    for rec in people.values():
        for _, raw in rec.get("lines", ()):
            if raw.startswith("2 PLAC "):
                for part in raw[7:].split(","):
                    tok = fold(part.strip())
                    if len(tok) >= 3:
                        q_places.add(tok)
    q_pids = set(people.keys())
    q_surns = {fold(s) for rec in people.values() for s in surnames_of(rec)}
    q_keys = set(keys)
    matched = []
    for c in comms:
        c_pids = set(c.get("people") or ())
        c_places = [fold(p) for p in (c.get("places") or ()) if p]
        c_surns = {fold(s) for s in (c.get("surnames") or ()) if s}
        c_keys = set()
        for sk in c.get("shared_sources") or ():
            try:
                pk = parse_key(str(sk))
                c_keys.add((pk[0], pk[1]))
            except SystemExit:
                continue
        hit_pid = bool(q_pids & c_pids)
        hit_key = bool(q_keys & c_keys)
        hit_place = any(cp == qp or (len(cp) >= 5 and cp in qp) for cp in c_places for qp in q_places)
        hit_surn = bool(q_surns & c_surns) if q_surns else True
        if hit_pid or hit_key or (hit_place and (not people or hit_surn or not c_surns)):
            matched.append(c)
    return matched


def _community_lines(comms):
    lines = []
    for c in comms[:2]:
        nm = c.get("name") or c.get("id") or "community"
        surns = c.get("surnames") or []
        shared = c.get("shared_sources") or []
        ledger = c.get("ledger") or ""
        parts = [f"Community: {nm} ({len(surns)} surnames" + (f", ledger: {ledger}" if ledger else "") + ")."]
        if shared:
            parts.append("Shared sources: " + ", ".join(str(x) for x in shared[:6])
                         + (f" (+{len(shared) - 6} more)" if len(shared) > 6 else "") + ".")
        parts.append("Scan shared registers across all community surnames at once (--community "
                     + str(c.get("id") or "") + ").")
        lines.append(" ".join(parts))
    return lines


def _extract_book_jurisdiction(line, match_start, skip_names):
    """Find a place/county word immediately preceding 'Book/Vol/Band/Liber' on line, or ''."""
    prefix = line[max(0, match_start - 55):match_start]
    # Keep only text after the last clause separator (; : | ( [)
    prefix = re.split(r"[;:|(\[]", prefix)[-1]
    tokens = re.findall(r"[A-ZÄÖÜ][A-Za-zäöüßÄÖÜ.-]{2,}", prefix)
    candidates = []
    for tok in tokens:
        ft = fold(tok.rstrip("."))
        if ft in JUR_STOPWORDS or ft in skip_names or len(ft) < 4:
            continue
        candidates.append(tok.rstrip("."))
    return candidates[-1] if candidates else ""


def report(q, res, people, caps):
    out = []
    say = out.append
    say("Query: " + q["label"])
    if q["names"]:
        say("  names searched: " + ", ".join(q["names"]))
    if q.get("wordlike"):
        say("  also ordinary words, so matched only after a given name or in a file name: " + ", ".join(sorted(q["wordlike"])))
    if q["sounds"]:
        say("  sound-alikes found in the corpus (Koelner + cross-linguistic; check each): " + ", ".join(q["sounds"]))
    if q.get("crosswalk_added"):
        say("  crosswalk equivalents also searched: " +
            ", ".join(f"{key_label(a)} -> {key_label(b)}" for a, b in q["crosswalk_added"]))
    comms = matching_communities(people, q["places"], q["keys"])
    for cl in _community_lines(comms):
        say("  " + cl)
    if q.get("cards"):
        say("")
        say("Person & disambiguation card (from tree.ged; do not revive withdrawn claims or confuse contemporaries)")
        out.extend("  " + cl for cl in q["cards"])
    if q["place_keys"]:
        pk = [key_label(k) for k in q["place_keys"]]
        cap = caps["keys"]
        say(f"  identifiers tied to {', '.join(q['places'])}: " + ", ".join(pk[:cap]) +
            (f" ... and {len(pk) - cap} more (--full)" if cap and len(pk) > cap else ""))

    places_f = [fold(p) for p in q["places"]]
    y0, y1 = q["years"] or (None, None)

    def _saved_priority(item):
        p, k, _img, by_key, d = item
        bp = fold(os.path.basename(p))
        in_place = any(pl in bp for pl in places_f) if places_f else False
        in_year = False
        if y0 is not None:
            ym = re.match(r"(1[5-9]\d\d|20\d\d)", os.path.basename(p))
            if ym and y0 <= int(ym.group(1)) <= y1:
                in_year = True
        return (not by_key, not in_place, not in_year, d)

    saved = sorted(res["saved"], key=_saved_priority)
    say("")
    say(f"Saved images ({len(saved)}, crops not listed): do not fetch these again unless the brief says re-read")
    groups = defaultdict(list)
    key_best_rank = {}
    for rank, (p, k, img, by_key, d) in enumerate(saved):
        groups[k].append((img, p))
        if k not in key_best_rank:
            key_best_rank[k] = rank
    lines = []
    for k in sorted(groups, key=lambda k: (key_best_rank.get(k, 999999), k is None, key_label(k) if k else "")):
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
        sw_items = sorted(res["sounds"].items(), key=lambda kv: -len(kv[1]))
        sw_cap = caps.get("sounds_words", 0)
        for word, occ in (sw_items[:sw_cap] if sw_cap else sw_items):
            occ = sorted(occ, reverse=True)
            say(f"  {word} ({len(occ)} lines)")
            for d, path, n, snip in occ[: caps["lines_per_file"] or None]:
                say(f"    {path}:{n}: {snip}")
        if sw_cap and len(sw_items) > sw_cap:
            say(f"  ... and {len(sw_items) - sw_cap} more sound-alike words (--full)")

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
        ocr_imgs = _film_ocr_cached(k)
        ocr_note = (f" | film_ocr.sqlite: {len(ocr_imgs)} frames cached ({_compact_int_spans(ocr_imgs, 4)})"
                    if ocr_imgs else "")
        say(f"  {key_label(k)}: {v['mentions']} lines{ocr_note}")
        rcov_cap = caps.get("reg_cov", 0)
        rcovs = v["coverage"][:rcov_cap] if rcov_cap else v["coverage"]
        for c in rcovs:
            say(f"    {c[2]}  ({c[0]}:{c[1]})")
        if rcov_cap and len(v["coverage"]) > rcov_cap:
            say(f"    ... and {len(v['coverage']) - rcov_cap} more Coverage: lines")
        for r in fmt_ranges(v["ranges"], caps["ranges"]):
            say("    range " + r)
        if k in q["keys"] or (not v["coverage"] and not v["ranges"]):
            for spath, sn, ssnip, _sd in v.get("snippets", [])[:3]:
                say(f"    line: {ssnip}  ({spath}:{sn})")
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


CAPS = {"default": dict(keys=15, saved=60, files_per_key=4, registers=12, ranges=6, reg_cov=10, sounds_words=0,
                        text_files=25, lines_per_file=3, rest_names=40, cited=25, coverage=60),
        "brief": dict(keys=6, saved=12, files_per_key=2, registers=4, ranges=3, reg_cov=2, sounds_words=2,
                      text_files=5, lines_per_file=1, rest_names=6, cited=4, coverage=10),
        "stamp": dict(keys=5, saved=10, files_per_key=2, registers=4, ranges=2, reg_cov=2, sounds_words=2,
                      text_files=4, lines_per_file=1, rest_names=5, cited=4, coverage=8),
        "full": dict(keys=0, saved=0, files_per_key=0, registers=0, ranges=0, reg_cov=0, sounds_words=0,
                     text_files=0, lines_per_file=0, rest_names=0, cited=0, coverage=0)}


# ---------------------------------------------------------------- stale lists

def _stale_acknowledged(full_line, pos):
    """True when an open item already notes that the saved image/range was saved or intentionally partial."""
    low = full_line.lower()
    if any(p in low for p in (
        "housekeeping:", "needs no action", "under the 17 nov rule",
        "death is answered", "reads done", "in part, superseded", "superseded, no longer needed",
    )):
        return True
    window = low[max(0, pos - 80):min(len(low), pos + 240)]
    return any(p in window for p in (
        "is saved", "are saved", "are now saved", "are all saved",
        "read in full and saved", "retried and closed", "retried and completed",
    ))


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
            if path == "open-questions.md" and (
                "retry" not in section.lower() or "since retried" in section.lower()
            ):
                continue
            if path == "tasks.md" and (not line.startswith("|") or re.search(r"(?i)\|\s*done\b", line)):
                continue
            if _stale_acknowledged(line, 0) and path == "tasks.md":
                continue
            # For tasks.md, check only the Task and Sources columns, not the Status history log.
            scan_text = "|".join(line.split("|")[:3]) if path == "tasks.md" else line
            found = sorted(ids_in_text(scan_text), key=lambda x: x[1])
            for i, (k, pos) in enumerate(found):
                if path == "open-questions.md" and _stale_acknowledged(line, pos):
                    continue
                end = found[i + 1][1] if i + 1 < len(found) else pos + 160
                tail = scan_text[pos:min(end, pos + 160)]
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
    for cl in _community_lines(matching_communities(people, q["places"], q["keys"])):
        say("  " + cl)
    plan_warnings = check_brief_mismatches(text, people)
    if plan_warnings:
        say("")
        say("0. WARNINGS (jurisdiction or vital-date mismatches against tree.ged; verify before dispatching):")
        for w in plan_warnings:
            say("  WARNING: " + w)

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
        ocr_imgs = _film_ocr_cached(k)
        say(f"  {key_label(k)} (plan line{'s' if len(e['lines']) > 1 else ''} {', '.join(map(str, e['lines'][:6]))}"
            + (f"; the plan asks for images {asked}" if asked else "") + f"): {len(saved)} saved images"
            + (f" ({', '.join(map(str, imgs[:20]))}{' ...' if len(imgs) > 20 else ''})" if imgs else "")
            + f", {len(reg['coverage'])} Coverage: lines, {reg['mentions']} lines in all"
            + (f", {len(ocr_imgs)} frames in film_ocr.sqlite" if ocr_imgs else ""))
        for a_, b_ in e["ranges"]:
            have = [i for i in imgs if a_ <= i <= b_]
            if have:
                say(f"    ALREADY SAVED in the range the plan asks for: images {', '.join(map(str, have[:20]))}")
            ocr_have = [i for i in ocr_imgs if a_ <= i <= b_]
            if ocr_have:
                say(f"    OCR ALREADY CACHED in film_ocr.sqlite for requested range: {len(ocr_have)} frames "
                    f"({_compact_int_spans(ocr_have, 5)}); query tools/film_ocr.py before stepping in browser")
        ours = lambda c: bool(nre and nre.search(fold_case(c[2])))      # lines naming these people first
        for c in sorted(reg["coverage"], key=lambda c: (ours(c), c[3]), reverse=True)[:8]:
            say(f"    {c[2][:320]}  ({c[0]}:{c[1]})")
        if len(reg["coverage"]) > 8:
            say(f"    ... and {len(reg['coverage']) - 8} more Coverage: lines (--key {key_label(k).replace(' ', '')})")
        for r in fmt_ranges(reg["ranges"], 5):
            say("    range " + r)
        if not reg["coverage"] and not reg["ranges"]:
            for spath, sn, ssnip, _sd in reg.get("snippets", [])[:3]:
                say(f"    line: {ssnip}  ({spath}:{sn})")
    if not keys:
        say("  none")

    # 2. books and volumes (jurisdiction-aware when a county/place precedes Book/Vol)
    people_saved = [p for p, *_ in res["saved"]]
    text_hits = [(f, n, snip, d) for f, hits in res["text"].items() for _, n, snip, d, _ in hits]
    skip_name_tokens = {fold(nm) for nm in q["names"]} | {
        fold(tok) for rec in people.values() for _, l in rec["lines"]
        if l.startswith("1 NAME ") for tok in re.findall(r"[A-Za-zÄÖÜäöüß]{3,}", l[7:])
    }
    books = {}
    known_jurs = {fold(p) for c in (cfg.CONFIG.get("communities") or ()) for p in (c.get("places") or ()) if len(p) >= 4}
    for p in people_saved:
        for m_cty in re.finditer(r"(?:deed|will|probate|minutes|estate|census)-(?:[A-Z]{2}-)?([A-Z][a-z]{3,})", os.path.basename(p)):
            known_jurs.add(fold(m_cty.group(1)))
    for n, line in enumerate(plan_lines, 1):
        for m in BOOK_RE.finditer(line):
            jur = _extract_book_jurisdiction(line, m.start(), skip_name_tokens)
            if jur:
                known_jurs.add(fold(jur))
            books.setdefault((jur, m.group(1), m.group(2)), []).append(n)
    say("")
    say(f"2. Books and volumes the plan names ({len(books)}): saved files and logged lines about these people "
        "that name a book of the same number (filtered by jurisdiction when stated).")
    quiet = 0
    for (jur, vol, page), lns in books.items():
        jur_f = fold(jur) if jur else ""
        rival_jurs = {rj for rj in known_jurs if rj != jur_f and len(rj) >= 4} if jur_f else set()

        def _same_jur(blob):
            if not jur_f:
                return True
            fb = fold(blob)
            if jur_f in fb:
                return True
            return not any(re.search(rf"(?<![a-z]){re.escape(rj)}(?![a-z])", fb) for rj in rival_jurs)

        fre = re.compile(rf"(?i)(?:Bk|Book|Vol|Band|Liber)[-_. ]?0*{re.escape(vol)}(?![A-Za-z0-9])")
        tre = re.compile(rf"(?:[Bb]ook|Bk\.?|[Vv]ol\.?|[Vv]olume|[Bb]and|[Ll]iber)\s+0*{re.escape(vol)}(?![A-Za-z0-9])"
                         + (rf"|(?<![\d/]){re.escape(vol)}/{page}(?!\d)" if page and vol.isdigit() else ""))
        files = [p for p in people_saved if fre.search(os.path.basename(p)) and _same_jur(os.path.basename(p))]
        if page:
            exact = [p for p in files if re.search(rf"(?i)(?:p|pp|page)[-_. ]?0*{page}(?!\d)", os.path.basename(p))]
            files = exact + [p for p in files if p not in exact]
        hits = sorted((h for h in text_hits if tre.search(h[2]) and _same_jur(h[0] + " " + h[2])),
                      key=lambda h: h[3], reverse=True)
        if not files and not hits:
            quiet += 1
            continue
        label_prefix = f"{jur} " if jur else ""
        say(f"  {label_prefix}Book {vol}" + (f" p. {page}" if page else "") + f" (plan line{'s' if len(lns) > 1 else ''} "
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


# ---------------------------------------------------------------- person cards & brief stamp

def _event_summary(lines, tags):
    for i, (_, raw) in enumerate(lines):
        m = re.match(r"^1 (\S+)", raw)
        if not m or m.group(1) not in tags:
            continue
        tag = m.group(1)
        dt, pl = "", ""
        for _, sub in lines[i + 1:]:
            if re.match(r"^1 ", sub):
                break
            if sub.startswith("2 DATE "):
                dt = sub[7:].strip()
            elif sub.startswith("2 PLAC "):
                pl = sub[7:].strip()
        if dt or pl:
            short_pl = ", ".join(p.strip() for p in pl.split(",")[:2]) if pl else ""
            return f"{tag.lower()} {dt}" + (f" ({short_pl})" if short_pl else "")
    return ""


def _first_year_in_rec(lines):
    for _, raw in lines:
        if raw.startswith("2 DATE "):
            m = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", raw)
            if m:
                return int(m.group(1))
    return None


GENERIC_PLAC_TOKENS = {
    "county", "township", "parish", "city", "town", "village", "state", "usa", "united", "states",
    "germany", "france", "ireland", "poland", "prussia", "england", "scotland", "british", "america",
    "kingdom", "duchy", "grand", "electorate", "amt", "kreis", "departement", "province", "district",
    "colony", "territory", "near", "creek", "river", "church", "evangelisch", "katholisch", "lutheran",
    "saint", "st", "north", "south", "east", "west", "upper", "lower", "new", "old",
}
US_STATES_FOLDED = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware",
    "florida", "georgia", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana",
    "maine", "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana",
    "nebraska", "nevada", "hampshire", "jersey", "mexico", "york", "carolina", "dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "wisconsin", "wyoming",
}
DEATH_RECORD_RE = re.compile(
    r"(?i)\b(?:estate|probate|will\b|administration|letters\s+testamentary|burial|obituary|"
    r"death\s+certificate|death\s+record|nachlass\w*|sterbe\w*|begr[aä]bnis\w*|succession|"
    r"inventaire|s[eé]pulture|d[eé]c[eè]s)\b"
)
LIVING_ENUM_RE = re.compile(
    r"(?i)\b(?:census|tax\s+list|city\s+directory|directory|poll\s+tax|voter|militia|volksz[aä]hlung|recensement)\b"
)


def _event_date_and_place(lines, tags):
    best_dt, best_pl = "", ""
    for i, (_, raw) in enumerate(lines):
        m = re.match(r"^1 (\S+)", raw)
        if not m or m.group(1) not in tags:
            continue
        dt, pl = "", ""
        for _, sub in lines[i + 1:]:
            if re.match(r"^1 ", sub):
                break
            if sub.startswith("2 DATE "):
                dt = sub[7:].strip()
            elif sub.startswith("2 PLAC "):
                pl = sub[7:].strip()
        if dt and not best_dt:
            best_dt = dt
        if pl and not best_pl:
            best_pl = pl
        if best_dt and best_pl:
            break
    return best_dt, best_pl


def _known_jurisdiction_map():
    """Map folded jurisdiction word -> display word from communities, place-jurisdictions.tsv, and US states."""
    jmap = {st: st.title() for st in US_STATES_FOLDED}
    for c in cfg.CONFIG.get("communities") or ():
        for p in c.get("places") or ():
            for tok in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", str(p)):
                ft = fold(tok)
                if ft not in GENERIC_PLAC_TOKENS:
                    jmap.setdefault(ft, tok)
    pj_path = os.path.join(PROJECT, "place-jurisdictions.tsv")
    if os.path.exists(pj_path):
        try:
            with open(pj_path, encoding="utf-8", errors="ignore") as fh:
                for raw in fh:
                    if not raw.strip() or raw.startswith("#") or raw.startswith("place\t"):
                        continue
                    cols = raw.split("\t")[:3]
                    for col in cols:
                        for part in col.split(","):
                            part = part.strip()
                            if re.search(r"(?i)\bCounty$", part):
                                cname = re.sub(r"(?i)\s+County$", "", part).strip()
                                if len(cname) >= 4 and fold(cname) not in GENERIC_PLAC_TOKENS:
                                    jmap.setdefault(fold(cname), cname)
                            elif len(part) >= 5 and " " not in part and fold(part) not in GENERIC_PLAC_TOKENS:
                                jmap.setdefault(fold(part), part)
        except OSError:
            pass
    return jmap


def check_brief_mismatches(text, people):
    """Check brief/plan lines for death-jurisdiction or post-death timeline mismatches against tree.ged."""
    if not people or not text:
        return []
    jmap = _known_jurisdiction_map()
    all_person_name_tokens = set()
    p_info = []
    for pid, rec in people.items():
        lines = rec.get("lines") or []
        raw_nm = next((l[7:].strip() for _, l in lines if l.startswith("1 NAME ")), "")
        disp_nm = raw_nm.replace("/", "").strip()
        given_part = raw_nm.split("/")[0].strip()
        first_given = given_part.split()[0] if given_part.split() else ""
        surns = expand_names(surnames_of(rec))
        for tok in re.findall(r"[A-Za-zÄÖÜäöüß]{3,}", disp_nm):
            all_person_name_tokens.add(fold(tok))
        for s in surns:
            all_person_name_tokens.add(fold(s))
        d_dt, d_pl = _event_date_and_place(lines, ("DEAT", "BURI"))
        if not d_pl:
            _, d_pl = _event_date_and_place(lines, ("BURI",))
        d_tokens = {
            fold(t) for t in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", d_pl)
            if fold(t) not in GENERIC_PLAC_TOKENS
        }
        d_yr = None
        if d_dt and not d_dt.upper().startswith(("AFT", "BET")):
            ym = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", d_dt)
            if ym:
                d_yr = int(ym.group(1))
        p_info.append({
            "pid": pid,
            "name": disp_nm or pid,
            "given_f": fold(first_given),
            "surns_f": {fold(s) for s in surns if s},
            "has_jr": bool(re.search(r"(?i)\b(?:jr|junior|ii)\b", disp_nm)),
            "deat_dt": d_dt,
            "deat_pl": d_pl,
            "deat_tokens": d_tokens,
            "deat_yr": d_yr,
        })

    warnings = []
    seen_w = set()
    raw_lines = text.splitlines()
    for lno, line in enumerate(raw_lines, 1):
        s = line.strip()
        if not s or s.startswith((">", "Prior work (", "  ", "- **URL")):
            continue
        if re.search(r"(?i)\b(?:ancillary|formerly|before\s+mov|moved\s+to|died\s+in|rival|homonym|other\s+|not\s+opened)\b", s):
            continue
        fl = fold_case(s).lower()
        line_words = re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", s)

        for p in p_info:
            named_here = (p["pid"] in s) or (
                p["given_f"] and len(p["given_f"]) >= 3
                and re.search(rf"(?<![a-z]){re.escape(p['given_f'])}(?![a-z])", fl)
                and any(re.search(rf"(?<![a-z]){re.escape(sf)}(?![a-z])", fl) for sf in p["surns_f"])
            )
            if not named_here and len(p_info) > 1:
                continue
            if not p["has_jr"] and re.search(r"(?i)\b(?:jr\.?|junior|younger|son\s+of|orphan\s+of|widow\s+of)\b", s):
                continue

            # Check A: asking for estate/probate/will/burial in a different county/state than recorded DEAT PLAC
            if p["deat_tokens"] and DEATH_RECORD_RE.search(s):
                window_f = fold_case(" ".join(raw_lines[max(0, lno - 2):min(len(raw_lines), lno + 1)])).lower()
                if not any(re.search(rf"(?<![a-z]){re.escape(dt)}(?![a-z])", window_f) for dt in p["deat_tokens"]):
                    explicit_places = []
                    for m_cty in re.finditer(r"\b([A-Z][a-zA-Z]{3,})\s+County\b", s):
                        cw = m_cty.group(1)
                        if fold(cw) not in GENERIC_PLAC_TOKENS:
                            explicit_places.append(cw)
                    for w in line_words:
                        if not w[0].isupper():
                            continue
                        fw = fold(w)
                        if fw in jmap and fw not in all_person_name_tokens and w not in explicit_places:
                            explicit_places.append(w)
                    if explicit_places:
                        key_w = ("jur", p["pid"], fold(explicit_places[0]))
                        if key_w not in seen_w:
                            seen_w.add(key_w)
                            warnings.append(
                                f"{p['pid']} {p['name']} died {p['deat_dt'] or '?'} in {p['deat_pl']}, "
                                f"but line {lno} asks for an estate/death record in '{explicit_places[0]}' "
                                "(check jurisdiction unless ancillary land is intended)."
                            )

            # Check B: asking for living enumeration (census/tax/directory) >3 years after recorded death
            if p["deat_yr"] and named_here and LIVING_ENUM_RE.search(s):
                if not re.search(r"(?i)\b(?:widow|heirs|children|estate|household\s+of)\b", s):
                    yrs = [int(y) for y in re.findall(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", s)]
                    if len(yrs) == 1 and yrs[0] > p["deat_yr"] + 3:
                        key_w = ("yr", p["pid"], yrs[0])
                        if key_w not in seen_w:
                            seen_w.add(key_w)
                            warnings.append(
                                f"{p['pid']} {p['name']} died {p['deat_dt']} (by {p['deat_yr']}), "
                                f"but line {lno} asks for a {yrs[0]} census/tax/directory record."
                            )
    return warnings


def _load_community_ledger_maps():
    """Load candidates and parcel remainders from configured sources/community-ledger-*.json files."""
    by_id = {}
    by_surn = defaultdict(list)
    rem_by_owner = defaultdict(list)
    try:
        import community_ledger as cl
        for slug, ap in cl.discover_ledgers(PROJECT):
            try:
                data = json.load(open(ap, encoding="utf-8"))
            except Exception:
                continue
            for c in data.get("candidates") or ():
                cid = c.get("id")
                if not cid:
                    continue
                entry = dict(c, _slug=slug)
                by_id[cid] = entry
                surn = c.get("surname") or ""
                if surn:
                    for v in expand_names([surn]):
                        by_surn[fold(v)].append(entry)
            for rem in cl.compute_parcel_remainders(data):
                if rem.get("owner"):
                    rem_by_owner[rem["owner"]].append(rem)
    except Exception:
        pass
    return by_id, by_surn, rem_by_owner


def build_person_cards(people):
    """Compact vitals, spouses, parent-link grade, withdrawn claims, tree contemporaries, and community-ledger rivals."""
    if not people:
        return []
    import person
    all_recs = person.load()
    led_by_id, led_by_surn, led_rem = _load_community_ledger_maps()
    # Index all INDI records by folded surname for contemporary/homonym lookup.
    by_surn = defaultdict(list)
    for oid, rec in all_recs.items():
        if not rec.get("lines") or not rec["lines"][0][1].endswith("INDI"):
            continue
        nm = next((l[7:].strip() for _, l in rec["lines"] if l.startswith("1 NAME ")), "?")
        yr = _first_year_in_rec(rec["lines"])
        ev = _event_summary(rec["lines"], ("BIRT", "CHR", "DEAT"))
        for s in expand_names(surnames_of(rec)):
            by_surn[fold(s)].append((oid, nm, yr, ev))

    cards = []
    for pid, rec in people.items():
        lines = rec["lines"]
        nm = next((l[7:].strip() for _, l in lines if l.startswith("1 NAME ")), "?")
        birt = _event_summary(lines, ("BIRT", "CHR", "BAPM"))
        deat = _event_summary(lines, ("DEAT", "BURI"))
        vitals = "; ".join(x for x in (birt, deat) if x) or "dates unknown"
        spouses = []
        for _, raw in lines:
            if raw.startswith("1 FAMS "):
                fid = raw[7:].strip()
                frec = all_recs.get(fid)
                if not frec:
                    continue
                marr = _event_summary(frec["lines"], ("MARR",))
                for _, fl in frec["lines"]:
                    if fl.startswith(("1 HUSB ", "1 WIFE ")):
                        sid = fl[7:].strip()
                        if sid != pid and sid in all_recs:
                            snm = next((l[7:].strip() for _, l in all_recs[sid]["lines"] if l.startswith("1 NAME ")), sid)
                            spouses.append(f"{snm} ({sid})" + (f", {marr}" if marr else ""))
        cards.append(f"{pid} {nm}: {vitals}" + (f" | spouses: {'; '.join(spouses[:3])}" if spouses else ""))
        for _, raw in lines:
            if raw.startswith("1 NOTE Parents:"):
                txt = raw[7:].strip()
                cards.append("  " + (txt if len(txt) <= 200 else txt[:197] + "..."))
                break
        for _, raw in lines:
            if raw.startswith("1 NOTE ") and re.search(
                r"(?i)\b(?:Withdrawn:|Removed relatives|not the same person|disproved|do not confuse)\b", raw
            ):
                txt = raw[7:].strip()
                cards.append("  CAUTION: " + (txt if len(txt) <= 220 else txt[:217] + "..."))

        # Surface community-ledger literacy, untraced land remainders, and unlinked rivals
        own_led = led_by_id.get(pid)
        if own_led:
            lit = own_led.get("literacy") or ""
            decs = own_led.get("deciding_records") or []
            bits = []
            if lit and lit != "unknown":
                bits.append(f"literacy={lit}")
            if own_led.get("residence"):
                bits.append(f"cluster={own_led['residence']}")
            if decs:
                d0 = decs[0] if len(decs[0]) <= 120 else decs[0][:117] + "..."
                bits.append(f"deciding={d0}")
            if bits:
                cards.append(f"  Ledger ({own_led['_slug']}): " + " | ".join(bits))
        for rem in led_rem.get(pid, ()):
            cards.append(
                f"  Untraced land remainder: {rem['remainder']} {rem['unit']} of {rem['total']} {rem['unit']} "
                f"unaccounted for ({rem['label']})"
            )

        my_yr = _first_year_in_rec(lines)
        rivals = []
        seen_r = {pid}
        for s in expand_names(surnames_of(rec)):
            for oid, onm, oyr, oev in by_surn.get(fold(s), ()):
                if oid in seen_r:
                    continue
                if my_yr and oyr and abs(my_yr - oyr) > 30:
                    continue
                seen_r.add(oid)
                rivals.append(f"{oid} {onm}" + (f" [{oev}]" if oev else ""))
        if rivals:
            cards.append("  Same-surname contemporaries in tree (check identity): " + "; ".join(rivals[:5])
                         + (f" (+{len(rivals) - 5} more)" if len(rivals) > 5 else ""))

        led_rivals = []
        seen_lr = {pid}
        for s in expand_names(surnames_of(rec)):
            for lc in led_by_surn.get(fold(s), ()):
                lcid = lc.get("id")
                if not lcid or lcid in seen_lr:
                    continue
                seen_lr.add(lcid)
                st_raw = lc.get("status", "")
                st_tag = "OPEN RIVAL" if st_raw == "rival_open" else ("ELIMINATED" if st_raw == "rival_eliminated" else st_raw)
                lit_tag = f", {lc['literacy']}" if lc.get("literacy") and lc.get("literacy") != "unknown" else ""
                dt_tag = f", d. {lc['death']}" if lc.get("death") else (f", b. {lc['birth']}" if lc.get("birth") else "")
                res_tag = f", {lc['residence']}" if lc.get("residence") else ""
                led_rivals.append(f"{lcid} {lc.get('name', '?')} [{st_tag}{lit_tag}{dt_tag}{res_tag}]")
        if led_rivals:
            cards.append("  Community-ledger homonyms/rivals (check literacy & dates): " + "; ".join(led_rivals[:5])
                         + (f" (+{len(led_rivals) - 5} more)" if len(led_rivals) > 5 else ""))
    return cards


def stamp_brief_file(path, cli_args, corpus, image_list):
    """Read brief at path, compute compact target-scoped prior work + person card, and write stamp in place."""
    raw = open(path, encoding="utf-8").read()
    m = BLOCK_RE.search(raw)
    if m:
        end_idx = raw.find("\nEnd of prior work.", m.end())
        if end_idx != -1:
            end_idx += len("\nEnd of prior work.")
            if end_idx < len(raw) and raw[end_idx] == "\n":
                end_idx += 1
        else:
            end_idx = len(raw)
        body = raw[:m.start()] + raw[end_idx:]
    else:
        body = raw

    ids = []
    for pid in list(cli_args.person) + BRIEF_ID_RE.findall(body):
        if pid not in ids:
            ids.append(pid)
    auto_keys = list(cli_args.key)
    for (kind, val), _pos in ids_in_text(body):
        spec = {"dgs": f"DGS{val.zfill(9)}", "film": f"film{val}", "archion": val,
                "ancestry": f"Ancestry{val}", "gallica": val, "nli": val,
                "szukaj": val, "findagrave": f"findagrave:{val}"}.get(kind)
        if spec and spec not in auto_keys:
            auto_keys.append(spec)
    ns = argparse.Namespace(
        person=ids, surname=list(cli_args.surname), place=list(cli_args.place),
        key=auto_keys[:8], year=cli_args.year, no_sound=cli_args.no_sound,
    )
    if not (ns.person or ns.surname or ns.place or ns.key):
        raise SystemExit(f"prior_work --stamp-brief: {path} names no @I...@ person and no record identifier; "
                         "put @I...@ on line 1 or pass --key.")
    q, people = build_query(ns, corpus, image_list)
    q["cards"] = build_person_cards(people)
    mismatches = check_brief_mismatches(body, people)
    if mismatches:
        for mw in mismatches:
            print(f"WARNING prior_work --stamp-brief ({path}): {mw}", file=sys.stderr)
    res = search(q, corpus, image_list)
    lines = report(q, res, people, CAPS["stamp"])
    warn_lines = [f"  WARNING (mismatch): {mw}" for mw in mismatches]
    hits = len(res["saved"]) + sum(len(v) for v in res["text"].values())
    block = "\n".join([
        f"Prior work (tools/prior_work.py, {date.today().isoformat()}, {hits} hits): {q['label']}",
        "Read this before starting. Do not fetch a saved image again or re-read a range listed here unless this brief says re-read.",
        *warn_lines,
        *lines,
        "End of prior work.",
    ]) + "\n"
    # Place stamp right after first paragraph/header line if replacing or inserting.
    if m:
        updated = raw[:m.start()] + block + raw[end_idx:]
    else:
        stripped = body.rstrip("\n")
        updated = stripped + "\n\n" + block
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(updated)
    return block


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
    base_keys = [(k[0], k[1]) for k in keys]
    base_ranges = {(k[0], k[1]): k[2] for k in keys}
    exp_keys, exp_ranges, xwalk_added = expand_crosswalk(base_keys, base_ranges, corpus)
    pkeys = [k for k in place_keys(a.place, corpus, image_list) if k not in exp_keys] if a.place else []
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
             keys=exp_keys, key_ranges=exp_ranges, crosswalk_added=xwalk_added,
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
    ap.add_argument("--stamp-brief", metavar="FILE", help="write compact Prior work + Person Card stamp into FILE in place")
    ap.add_argument("--rebuild-cache", action="store_true", help="rebuild scratch/prior_work.sqlite from scratch")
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

    corpus = load_corpus(rebuild_cache=a.rebuild_cache)
    image_list = image_paths()
    if a.stamp_brief:
        block = stamp_brief_file(a.stamp_brief, a, corpus, image_list)
        print(f"prior_work: stamped {a.stamp_brief} ({len(block)} chars)")
        return 0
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
    if a.brief_block and people:
        q["cards"] = build_person_cards(people)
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
