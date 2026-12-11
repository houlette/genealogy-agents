#!/usr/bin/env python3
"""Build the family website from tree.ged, biographies.md, stories/ and sources/.

Usage: python3 tools/build_site.py            (writes site/ and private/)
       python3 tools/build_site.py --report   (also lists unmatched stories and places)

Needs the Python packages markdown and Pillow. The site's settings (its name,
whose name the pages use, the regions and countries, the story footer) are in
site-src/site.json; see site-src/README.md for every input file.

Output, both git-ignored:
  site/      static files every approved reader may load: the page, the code,
             data/public.json (deceased people), and img/ (record images that
             site-src/rights.json allows to be shown).
  private/   private.json and img/, read only by the sign-in app
             (family-app/), which hands each reader the living relatives and
             recent stories their grandparents rule allows.

Privacy rules (site-src/README.md, "Living relatives"):
  - living: no death record and a birth year, recorded or estimated, after
    the project's living cutoff (tools/living.py). Public data keeps only an
    ID, sex and family links for them, so charts can show "Living relative".
  - recent: deceased, with a living child or grandchild. Their names, dates,
    places and events are public, but their stories, notes, citations and
    images are private, since those often name living relatives.
  - any image of a 1940 or 1950 census is private.
Compiled by Claude, 9 November 2026; made project-neutral for genealogy-agents, 17 November 2026.
"""
import glob
import gzip
import hashlib
import html
from html.parser import HTMLParser
import json
import os
import re
import shutil
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import living as livingmod  # noqa: E402
import project_config as cfg  # noqa: E402

SITE, PRIV, SRC = "site", "private", "site-src"
REPORT = "--report" in sys.argv
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
SKIP_TAGS = {"NOTE", "SOUR", "OBJE", "FAMC", "FAMS", "NAME", "SEX"}

# Settings in site-src/site.json; keys it leaves out take these values.
# Patterns are regular expressions that must work in both Python and JavaScript.
SITE_DEFAULTS = {
    "name": "Our Family History",
    "owner_name": None,       # who receives contributions and requests; default: owner in project.json
    "root_name": None,        # what the pages call the root person ("Alex's ancestors"); default: owner_name
    "story_footer": "",       # a line under every story chapter, such as a draft warning
    "history_footer": "",     # a line under the historical events, such as "not yet checked against sources"
    "origins_note": "",       # added to the explanation of the "Where the family came from" chart
    "request_example": "for example, \"Aunt Carol's daughter\"",
    "root": None,             # the person whose ancestors the site follows, if not the project's root (a child, to show both parents' sides)
    "joined_trees": [],       # other GEDCOM files shown on the site alongside tree.ged; see tools/join_trees.py
    # Region codes for matching historical events (site-src/history-events.json) to people.
    "regions": [
        ["France", "fr"], ["Germany|Deutschland|Prussia|Heiliges", "de"], ["Poland|Polska", "pl"],
        ["Ireland", "ie"], ["Scotland", "sco"], ["England", "eng"], ["Wales", "wal"],
        ["Netherlands|Holland", "nl"], ["Italy|Italia", "it"], ["Sweden|Norway|Denmark", "scand"],
        ["Canada", "ca"], ["USA|America", "us"],
    ],
    # Birthplace colours, tested in list order; color is a palette slot from 1 to 6 (style.css).
    "countries": [
        {"label": "America", "match": "USA|America", "color": 1},
        {"label": "France", "match": "France", "color": 2},
        {"label": "Germany", "match": "Germany|Deutschland|Prussia|Heiliges", "color": 3},
        {"label": "Britain and Ireland", "match": "Ireland|Scotland|England|Wales", "color": 4},
        {"label": "Poland", "match": "Poland|Polska", "color": 5},
    ],
}


def load_site_config(path=None):
    """site-src/site.json merged over SITE_DEFAULTS, with the names filled in from project.json."""
    conf = dict(SITE_DEFAULTS)
    path = path or os.path.join(cfg.PROJECT_DIR, SRC, "site.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            conf.update({k: v for k, v in json.load(f).items() if not k.startswith("_")})
    conf["owner_name"] = conf["owner_name"] or cfg.OWNER
    conf["root_name"] = conf["root_name"] or conf["owner_name"]
    return conf


SITE_CONF = load_site_config()
REGION_WORDS = [(pat, code) for pat, code in SITE_CONF["regions"]]


# ---------- helpers ----------

def _resolve_dual_year(y_str, slash_str):
    y = int(y_str)
    if not slash_str:
        return y
    if len(slash_str) == 4:
        return int(slash_str)
    tail = int(slash_str)
    cand = (y // 100) * 100 + tail
    return cand + 100 if cand < y else cand


def sort_year(d):
    m = re.search(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})(?:/(\d{2,4}))?", d or "")
    if not m:
        return None
    yr = _resolve_dual_year(m.group(3), m.group(4))
    return round(yr + MONTHS.get(m.group(2) or "", 0) / 12 + (int(m.group(1) or 1) - 1) / 365, 3)


SPAN_TAGS = {"RESI", "OCCU", "EDUC", "TITL", "PROP", "MILI"}
SPAN_LABELS = {"Lived", "Occupation", "Education", "Title", "Property", "Military service", "Military Service"}


def span_end_year(d, tag="", label=""):
    """End year of a multi-year span (FROM ... TO ..., or a range on an ongoing status tag), else None."""
    raw = (d or "").strip()
    if not raw:
        return None
    m_from = re.match(r"^FROM\s+(.+?)\s+TO\s+(.+)$", raw, re.I)
    if m_from:
        y1, y2 = sort_year(m_from.group(1)), sort_year(m_from.group(2))
        if y1 and y2 and int(y2) > int(y1):
            return round(y2, 3)
        return None
    if tag in SPAN_TAGS or label in SPAN_LABELS:
        m_bet = re.match(r"^(?:BET\s+)?(.+?)(?:\s+(?:AND|TO)\s+|\s*[-–]\s*)(.+)$", raw, re.I)
        if m_bet:
            y1, y2 = sort_year(m_bet.group(1)), sort_year(m_bet.group(2))
            if y1 and y2 and int(y2) > int(y1) and int(y2) - int(y1) <= 60:
                return round(y2, 3)
    return None


def pretty_date(d):
    d = (d or "").replace("ABT ", "about ").replace("BEF ", "before ").replace("AFT ", "after ").replace("EST ", "about ")
    d = re.sub(r"BET (.+) AND (.+)", r"\1 to \2", d)
    d = re.sub(r"FROM (.+) TO (.+)", r"\1 to \2", d)
    return re.sub(r"\b([A-Z]{3})\b", lambda m: m.group(1).title(), d)


ARCHAIC_GERMAN_OR_FRENCH = re.compile(
    r"\b(Vorderösterreich|Niederstift|Hochstift|Herrschaft|Reichsstadt|Kurmainz|Kurpfalz|Kurbayern|Ems-Supérieur|Bas-Rhin)\b"
)
SUB_OR_ADMIN = re.compile(
    r"\b(County|Co\.|Kreis|Amt|Township|Twp\.?|Parish|Voivodeship|Department|Province|Colony|Governorate)\b", re.I
)
SITE_LEAD = re.compile(
    r"(^\d|\b(St\.|Saint|Sainte|Church|Chapel|Cathedral|Hospital|Infirmary|Home|Sanitarium|Cemetery|Graveyard|Hof|Farm|Street|Ave|Road|Lot)\b)",
    re.I,
)


def short_place(p):
    if not p:
        return ""
    if ARCHAIC_GERMAN_OR_FRENCH.search(p):
        return re.sub(r", USA$", "", p)
    return re.sub(r", (USA|France|Germany)$", "", p)


def regions(place):
    return sorted({r for pat, r in REGION_WORDS if re.search(pat, place or "")})


def surnames():
    out = {}
    with open(cfg.TREE, encoding="utf-8") as f:
        text = f.read()
    for chunk in re.split(r"(?m)^(?=0 )", text):
        m = re.match(r"0 @(I\d+)@ INDI\b", chunk)
        nm = m and re.search(r"(?m)^1 NAME [^\n/]*/([^/\n]*)/", chunk)
        if nm:
            out[m.group(1)] = nm.group(1).strip()
    return out


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------- images ----------

RIGHTS = {"show": [], "never": []}   # loaded from site-src/rights.json in main()
EXTRA_SOURCE_DIRS = []               # optional sources_dir folders from joined_trees


# ---------- record images kept in the archive (tools/sources_archive.py) ----------
# A project that keeps its images in S3 may have none of them on disk. An image still counts when the manifest lists it;
# its web copy is reused from site/img or private/img, and only an image with no web copy yet is fetched, one at a time,
# into a temporary file. Without this a build on such a disk finds no images, and a deploy deletes them all from the site.
_ARCHIVE = {}
_SKIPPED_ARCHIVE = set()


def archive():
    if not _ARCHIVE:
        import sources_archive as sa
        st = sa.settings()
        _ARCHIVE.update(sa=sa, s=st, listed=set(sa.read_manifest(os.path.join(cfg.PROJECT_DIR, st["manifest"]))))
    return _ARCHIVE


def resolve_source_path(f):
    """Resolve a 'sources/...' path against local disk, the S3 manifest, or joined_trees sources_dir folders."""
    if not f:
        return None
    if os.path.exists(f) or f in archive()["listed"]:
        return f
    rel = f[len("sources/"):] if f.startswith("sources/") else f
    base = os.path.basename(f)
    for sdir in EXTRA_SOURCE_DIRS:
        for cand in (os.path.join(sdir, rel), os.path.join(sdir, f), os.path.join(sdir, base)):
            if os.path.exists(cand):
                return cand
    return None


def have_image(f):
    return resolve_source_path(f) is not None


_S3_DISABLED = False


def fetch_image(f):
    """A temporary local copy of an archived image, or None. The caller deletes it."""
    global _S3_DISABLED
    a = archive()
    if _S3_DISABLED or not a["s"].get("bucket") or f not in a["listed"] or not shutil.which("aws"):
        return None
    import subprocess
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(f)[1])
    os.close(fd)
    url = a["sa"].s3_url(a["s"]) + f[len("sources/"):]
    try:
        r = subprocess.run(a["sa"].aws(["s3", "cp", url, tmp, "--only-show-errors"], a["s"]),
                           capture_output=True, text=True)
        if r.returncode == 0:
            return tmp
        err = (r.stderr or "") + (r.stdout or "")
        if any(msg in err for msg in ("could not be found", "Unable to locate credentials",
                                      "Could not connect to the endpoint", "Operation not permitted")):
            _S3_DISABLED = True
    except OSError:
        _S3_DISABLED = True
    if os.path.exists(tmp):
        os.remove(tmp)
    return None


def files_in(citation):
    """Image files a citation points to, including images beside a cited .md."""
    out = []
    for f in re.findall(r"sources/[^ ;),]+", citation):
        f = f.rstrip(".")
        if re.search(r"\.(jpe?g|png)$", f, re.I):
            resolved = resolve_source_path(f)
            if resolved:
                out.append(resolved)
        elif f.endswith(".md"):
            stem = f[:-3]
            near = set(glob.glob(glob.escape(stem) + "*")) | {g for g in archive()["listed"] if g.startswith(stem)}
            rel_stem = stem[len("sources/"):] if stem.startswith("sources/") else stem
            for sdir in EXTRA_SOURCE_DIRS:
                near |= set(glob.glob(glob.escape(os.path.join(sdir, rel_stem)) + "*"))
            out += sorted(g for g in near
                          if re.search(r"\.(jpe?g|png)$", g, re.I) and not os.path.basename(g)[len(os.path.basename(stem)):].lstrip("-_").startswith(("p0", "page")))
    seen = []
    for f in out:
        if f not in seen:
            seen.append(f)
    return seen[:6]


def allowed(citation):
    if any(re.search(p, citation, re.I) for p in RIGHTS["never"]):
        return False
    return any(re.search(p, citation, re.I) for p in RIGHTS["show"])


KINDS = [
    (r"portrait|family-photo|photograph", "Family photographs", "Family photograph"),
    (r"census", "Censuses", "Census"),
    (r"baptism|christening", "Births and baptisms", "Baptism record"),
    (r"birth", "Births and baptisms", "Birth record"),
    (r"marriage", "Marriages", "Marriage record"),
    (r"headstone", "Deaths and burials", "Headstone"),
    (r"obituary|funeral", "Deaths and burials", "Obituary"),
    (r"burial", "Deaths and burials", "Burial record"),
    (r"death", "Deaths and burials", "Death record"),
    (r"passenger|arrival|manifest", "Arrivals and citizenship", "Passenger list"),
    (r"naturalization|oath", "Arrivals and citizenship", "Naturalization record"),
    (r"draft", "Military", "Draft card"),
    (r"muster", "Military", "Muster roll"),
    (r"morning-report", "Military", "Army morning report"),
    (r"wwi|wwii|pow|service|pension|military", "Military", "Military record"),
    (r"will|probate|estate|orphans|inventory|administration|renunciation|codicil", "Wills and estates", "Probate record"),
    (r"deed|grant|plat|survey|lease|agreement|tax|notarial|tabellionage|court|equity|deposition|pardon|bond", "Land and court records", "Court or land record"),
]
MONTH_NAMES = "January February March April May June July August September October November December".split()


def sidecar_of(path):
    """The note beside an image: the same name, or the name with trailing parts such as -crop removed."""
    stem = os.path.splitext(path)[0]
    for _ in range(5):
        if os.path.exists(stem + ".md"):
            return stem + ".md"
        if "-" not in os.path.basename(stem):
            break
        stem = stem.rsplit("-", 1)[0]
    return None


SAFE_HTML_TAGS = {
    "p", "br", "strong", "b", "em", "i", "code", "ul", "ol", "li",
    "blockquote", "h3", "h4", "h5", "a", "span", "sup", "sub",
}
SAFE_HTML_VOID = {"br"}
SAFE_HREF_RE = re.compile(r"^(?:https?://|#/|mailto:)", re.I)


class _SafeHTMLFilter(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed"):
            self._skip_depth += 1
            return
        if self._skip_depth or t not in SAFE_HTML_TAGS:
            return
        clean_attrs = []
        for k, v in attrs:
            kl = (k or "").lower()
            if t == "a" and kl == "href" and v and SAFE_HREF_RE.match(v.strip()):
                clean_attrs.append(f' href="{html.escape(v.strip(), quote=True)}"')
                if v.strip().lower().startswith(("http://", "https://")):
                    clean_attrs.append(' target="_blank" rel="noopener"')
            elif t == "span" and kl in ("class", "data-k", "data-w", "data-side"):
                clean_attrs.append(f' {kl}="{html.escape(v or "", quote=True)}"')
            elif t == "span" and kl == "data-cap":
                clean_attrs.append(" data-cap")
        self.out.append(f"<{t}{''.join(clean_attrs)}>")

    def handle_startendtag(self, tag, attrs):
        t = tag.lower()
        if not self._skip_depth and t in SAFE_HTML_VOID:
            self.out.append(f"<{t}>")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if not self._skip_depth and t in SAFE_HTML_TAGS and t not in SAFE_HTML_VOID:
            self.out.append(f"</{t}>")

    def handle_data(self, data):
        if not self._skip_depth:
            self.out.append(html.escape(data, quote=False))

    def handle_entityref(self, name):
        if not self._skip_depth:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self._skip_depth:
            self.out.append(f"&#{name};")


def _sanitize_rendered_html(raw_html):
    if not raw_html:
        return ""
    p = _SafeHTMLFilter()
    p.feed(raw_html)
    p.close()
    return "".join(p.out)


def _clean_sidecar_excerpt(s, names_map=None, living_set=None):
    s = re.sub(r"(?m)^>\s?", "", s or "")
    s = re.sub(r"\bTODO\b[^.\n]*\.?", "", s, flags=re.I)
    s = re.sub(r"\((?:claude|gemini|gpt|argon|neon|opus|sonnet|haiku)[^)]*\)", "", s, flags=re.I)
    s = re.sub(r"\b(?:claude-sub-\d+|gemini-[a-z0-9-]+)\b", "", s, flags=re.I)
    if names_map is not None:
        lv = living_set or set()
        s = re.sub(r"@(I\d+)@", lambda m: (names_map.get(m.group(1)) or "") if m.group(1) not in lv else "", s)
    else:
        s = re.sub(r"@I\d+@", "", s)
    s = re.sub(r"@F\d+@", "", s)
    s = re.sub(r"[`*_]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:700]


def _extract_sidecar_translation(text):
    """Extract a plain translation or reading summary from a pre-1901 sidecar note."""
    t = re.search(r"(?m)^(?:[-*] )?\**(?:English )?Translation\**:\**\s*(.+)$", text, re.I)
    if t:
        return _clean_sidecar_excerpt(t.group(1))
    sec = re.search(r"(?ms)^#{2,4}\s*(?:English )?Translation\b[^\n]*\n+(.+?)(?=\n#{1,4}\s|\Z)", text, re.I)
    if sec:
        return _clean_sidecar_excerpt(sec.group(1))
    rd = re.search(
        r"(?m)^(?:[-*] )?\**(?:Reading|Summary|English summary|Entries read on the saved image)(?: of the (?:entry|page))?(?: \([^)]*\))?\**[.:]\**\s*(.+)$",
        text, re.I,
    )
    if rd:
        return _clean_sidecar_excerpt(rd.group(1))
    sec2 = re.search(r"(?ms)^#{2,4}\s*(?:Summary|What (?:it|the record) says)\b[^\n]*\n+(.+?)(?=\n#{1,4}\s|\Z)", text, re.I)
    if sec2:
        return _clean_sidecar_excerpt(sec2.group(1))
    return ""


PALEO_GLOSS = [
    (r"\b7bris\b|\bSeptembr\w*", "September (7th Roman month)"),
    (r"\b8bris\b|\bOctobr\w*", "October (8th Roman month)"),
    (r"\b9bris\b|\bNovembr\w*", "November (9th Roman month)"),
    (r"\b10bris\b|\bXbris\b|\bDecembr\w*", "December (10th Roman month)"),
    (r"\beodem\b", "on the same day (Latin)"),
    (r"\bhuius\b|\beiusdem\b", "of the same month or place (Latin)"),
    (r"\bbaptizavit\b|\bbaptizatus\b|\bbaptizata\b", "baptized (Latin)"),
    (r"\bconiugi\b|\bconjugi\b|\buxor\w*|\bux\.", "wife / spouse (Latin)"),
    (r"\bpatrin[ia]\w*|\blevant\w*|\bsuscept\w*", "godparents / sponsors (Latin)"),
    (r"\bfilius\b|\bfilia\b|\bfamellam\b|\binfans\b", "son / daughter / child (Latin)"),
    (r"\bcopulat\w*|\bmatrimoni\w*", "joined in marriage (Latin)"),
    (r"\bsepult\w*|\bobijt\b|\bobiit\b", "buried / died (Latin)"),
    (r"\bvidua\b|\bviduus\b", "widow / widower (Latin)"),
    (r"\behel(?:ich\w*|\.)|\behl\.", "legitimate / lawful (German)"),
    (r"\bTochter\b|\bTöchterlein\b", "daughter (German)"),
    (r"\bSohn\b|\bSöhnlein\b", "son (German)"),
    (r"\bEhefrau\b|\bHausfrau\b", "wife (German)"),
    (r"\bWittib\b|\bWittwe\b|\bWittwer\b", "widow / widower (German)"),
    (r"\bGevatter\w*|\bTaufzeug\w*|\bPaten\b", "godparents / sponsors (German)"),
    (r"\bgetauft\b|\bgetaufft\b", "baptized (German)"),
    (r"\bgeboren\b|\bgebohren\b", "born (German)"),
    (r"\bgestorben\b|\bbegraben\b", "died / buried (German)"),
    (r"\bbaptisé\w*|\bbaptizé\w*", "baptized (French)"),
    (r"\bépouse\b|\bfemme\b", "wife (French)"),
    (r"\bparoisse\b", "parish (French)"),
]


def _as_text(v):
    if isinstance(v, list):
        return "\n".join(str(x) for x in v if x is not None)
    return str(v or "")


def _pretty_iso_date(s):
    s = (s or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(3))} {MONTH_NAMES[int(m.group(2)) - 1]} {m.group(1)}"
    m2 = re.match(r"^(\d{4})-(\d{2})$", s)
    if m2 and 1 <= int(m2.group(2)) <= 12:
        return f"{MONTH_NAMES[int(m2.group(2)) - 1]} {m2.group(1)}"
    return s


def _strip_nested_parens(s):
    out = re.sub(r"\s*\([^()]*\)", "", s or "")
    return re.sub(r"\s+", " ", out).strip(" ,;:")


def _clean_paleo_note(s):
    s = re.sub(r"\b(?:claude-sub-\d+|gemini-[a-z0-9-]+)\b", "a reader", s or "", flags=re.I)
    s = re.sub(r"\b(?:image[12]\.(?:jpg|png|webp)|argon|opus|neon|haiku|sonnet|claude|gemini|gpt)\b", "the scan", s, flags=re.I)
    s = re.sub(r"\b(?:blind|informed)\s+reading\b", "reading", s, flags=re.I)
    s = re.sub(r"\bTODO\b[^.\n]*\.?", "", s, flags=re.I)
    s = re.sub(r"@[IF]\d+@", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _norm_paleo_lang(raw, text=""):
    raw_l = (raw or "").lower()
    if "latin" in raw_l and "german" in raw_l:
        return "Latin & German Kurrent"
    if "latin" in raw_l:
        return "Latin"
    if "german" in raw_l:
        return "German Kurrent"
    if "french" in raw_l:
        return "French"
    if "polish" in raw_l:
        return "Polish"
    if "english" in raw_l:
        return "Early English"
    if re.search(r"\b(baptizavit|patrini|coniugi|uxor|filius|filia|7bris|8bris|9bris)\b", text, re.I):
        return "Latin"
    if re.search(r"\b(getauft|geboren|Tochter|Sohn|Gevatter|Ehefrau|Kirchenbuch)\b", text):
        return "German Kurrent"
    if re.search(r"\b(baptisé|épouse|paroisse|fils|fille)\b", text, re.I):
        return "French"
    return "Historical manuscript"


def _match_in_orig(aw, orig):
    aw = (aw or "").strip()
    if not aw or not orig:
        return aw
    orig_l = orig.lower()
    if aw.lower() in orig_l:
        return aw
    parts = [p.strip() for p in re.split(r"\s*(?:\.\.\.|…|/|\bor\b|\[.*?\])\s*", aw) if len(p.strip()) >= 3]
    hits = [p for p in parts if p.lower() in orig_l]
    return max(hits, key=len) if hits else aw


def _extract_md_transcription(text):
    for m in re.finditer(r"(?ms)^#{2,4}\s*([^\n]+)\n+(.+?)(?=\n#{1,4}\s|\Z)", text or ""):
        head = m.group(1).strip()
        body = m.group(2).strip()
        if re.search(r"multi-vendor|two-vendor|dual-vendor|paleography readings", head, re.I):
            continue
        if re.search(r"^(?:Transcription|Household Transcription|Verbatim|Text|Original|Reading)\b", head, re.I):
            lines = []
            for ln in body.splitlines():
                ln_s = ln.strip()
                if not ln_s or ln_s.startswith("|"):
                    continue
                if re.match(r"^(?:First|Second|Third|Right|Left|Entry|Line)\b.*:$", ln_s) and len(ln_s) < 60:
                    continue
                ln_s = re.sub(r"^>\s*", "", ln_s).strip("`").strip()
                ln_s = ln_s.replace("**", "")
                ln_s = re.sub(r"\s*---+\s*$", "", ln_s).strip()
                if ln_s and ln_s != "---":
                    lines.append(ln_s)
            if lines:
                return "\n".join(lines[:20])[:1400]
    return ""


def enrich_magic_lens(pub_imgs, living_only_names, names_map=None, living_set=None):
    """Link full-page / close-up image pairs and attach pre-1901 paleography 'lens' data from readings.json and sidecars."""
    by_base = {}
    for key, im in pub_imgs.items():
        stem = os.path.splitext(im["file"])[0]
        is_crop = bool(re.search(r"[-_]crop(?:[-_][a-z0-9]+)?$", stem, flags=re.I))
        base = re.sub(r"[-_](?:crop(?:[-_][a-z0-9]+)?|full|page)$", "", stem, flags=re.I)
        by_base.setdefault(base, {"crops": [], "pages": []})["crops" if is_crop else "pages"].append(key)
    for grp in by_base.values():
        if grp["crops"] and grp["pages"]:
            c0, p0 = grp["crops"][0], grp["pages"][0]
            for pk in grp["pages"]:
                pub_imgs[pk]["crop_key"] = c0
            for ck in grp["crops"]:
                pub_imgs[ck]["page_key"] = p0

    readings_index = {}
    for rdir in ("sources", *EXTRA_SOURCE_DIRS):
        if not os.path.isdir(rdir):
            continue
        for jpath in sorted(glob.glob(os.path.join(rdir, "*readings*.json"))):
            try:
                with open(jpath, encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                continue
            if not isinstance(d, dict) or not isinstance(d.get("readings"), list):
                continue
            for slot in ("crop", "page"):
                val = d.get(slot) or (d.get("context") or {}).get(slot) or ""
                bn = os.path.basename(val)
                if bn and (bn not in readings_index or slot == "crop"):
                    readings_index[bn] = d

    lens_count = 0
    for key, im in pub_imgs.items():
        yr = im.get("yr")
        if not yr or yr > 1900:
            continue
        fn = im["file"]
        path = resolve_source_path(os.path.join("sources", fn)) or os.path.join("sources", fn)
        rd_doc = readings_index.get(fn)
        if not rd_doc:
            stem = os.path.splitext(path)[0]
            base = re.sub(r"[-_](?:crop(?:[-_][a-z0-9]+)?|full|page)$", "", stem, flags=re.I)
            for cand in (stem + "-readings.json", base + "-readings.json"):
                if os.path.exists(cand):
                    rd_doc = read_json(cand, None)
                    if isinstance(rd_doc, dict) and isinstance(rd_doc.get("readings"), list):
                        break
                    rd_doc = None

        orig, alt, plain, lang = "", "", im.get("tr") or "", ""
        spots, notes = [], []

        if rd_doc:
            ctx = rd_doc.get("context") or {}
            scored = []
            for r in (rd_doc.get("readings") or []):
                b = r.get("blind")
                if not isinstance(b, dict):
                    continue
                t = _as_text(b.get("transcription")).strip()
                if not t:
                    continue
                inf_yes = sum(1 for ex in ((r.get("informed") or {}).get("expected") or []) if isinstance(ex, dict) and ex.get("found") == "yes")
                sc = len(t) - 80 * t.lower().count("illegible") + 15 * len(b.get("persons") or []) + 25 * inf_yes
                scored.append((sc, t, b))
            scored.sort(key=lambda x: -x[0])
            if scored:
                _, orig, best = scored[0]
                orig = orig[:1400]
                if len(scored) >= 2:
                    t2 = scored[1][1][:900]
                    norm1 = re.sub(r"[\W_]+", "", orig.lower())
                    norm2 = re.sub(r"[\W_]+", "", t2.lower())
                    if norm2 and norm2 != norm1:
                        alt = t2
                lang = _norm_paleo_lang(ctx.get("language"), orig)
                for dt in (best.get("dates") or []):
                    if not isinstance(dt, dict):
                        continue
                    aw = _match_in_orig(dt.get("as_written"), orig)
                    nm = _pretty_iso_date(dt.get("normalized"))
                    wh = _strip_nested_parens(dt.get("what"))
                    if aw and nm and aw.lower() != nm.lower() and len(aw) <= 60 and "illegible" not in aw.lower():
                        spots.append({"w": aw, "m": nm + (f" ({wh})" if wh and len(wh) < 36 else ""), "k": "date"})
                for p in (best.get("persons") or []):
                    if not isinstance(p, dict):
                        continue
                    aw = _match_in_orig(p.get("name_as_written"), orig)
                    nm = (p.get("name_normalized") or "").strip()
                    rl = _strip_nested_parens(p.get("role"))
                    occ = _strip_nested_parens(p.get("occupation_or_status"))
                    if aw and len(aw) <= 55 and "illegible" not in aw.lower():
                        desc = nm or aw
                        extra = ", ".join(x for x in (rl, occ) if x and x.lower() not in desc.lower())
                        if extra:
                            desc = f"{desc} ({extra})"
                        spots.append({"w": aw, "m": desc, "k": "person"})
                if not plain:
                    rels = []
                    for rel in (best.get("relationships") or [])[:5]:
                        if isinstance(rel, str) and rel.strip():
                            rs = rel.strip()
                            rels.append(rs if rs[-1] in ".!?" else rs + ".")
                    if rels:
                        plain = " ".join(rels)[:700]
                for u in (best.get("uncertain") or [])[:3]:
                    if isinstance(u, dict):
                        fw = (u.get("field_or_word") or u.get("reading") or "").strip()
                        nt = _clean_paleo_note(u.get("notes") or u.get("note") or "")
                        alts = [a.strip() for a in (u.get("alternatives") or []) if isinstance(a, str) and a.strip()]
                        if fw and (nt or alts):
                            line = f"\"{fw}\": " + (f"also readable as {', '.join(alts[:3])}. " if alts else "") + nt
                            notes.append(line.strip()[:240])
                    elif isinstance(u, str) and u.strip() and len(u) < 220:
                        notes.append(_clean_paleo_note(u))

        side = sidecar_of(path)
        if side and (not orig or not plain):
            with open(side, encoding="utf-8") as f:
                md_txt = f.read()
            if not orig:
                orig = _extract_md_transcription(md_txt)
            if orig and not lang:
                lang = _norm_paleo_lang("", orig + " " + im.get("cite", ""))

        if orig:
            seen_w = {sp["w"].lower() for sp in spots}
            for pat, meaning in PALEO_GLOSS:
                m = re.search(pat, orig, re.I)
                if m and m.group(0).lower() not in seen_w and len(spots) < 8:
                    seen_w.add(m.group(0).lower())
                    spots.append({"w": m.group(0), "m": meaning, "k": "term"})

        # Deduplicate spots while keeping up to 8
        uniq_spots, seen_sp = [], set()
        for sp in spots:
            kl = sp["w"].strip().lower()
            if kl and kl not in seen_sp:
                seen_sp.add(kl)
                uniq_spots.append(sp)
            if len(uniq_spots) >= 8:
                break

        if len(orig) < 12 and len(uniq_spots) < 2:
            continue

        if plain:
            plain = _clean_sidecar_excerpt(plain, names_map, living_set)
        if im.get("tr"):
            im["tr"] = _clean_sidecar_excerpt(im["tr"], names_map, living_set)
        lens = {"lang": lang or "Historical manuscript", "orig": orig, "plain": plain, "spots": uniq_spots}
        if alt:
            lens["alt"] = alt
        if notes:
            lens["notes"] = notes

        blob_low = json.dumps(lens, ensure_ascii=False).lower()
        if any(re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low) for lnm in living_only_names):
            continue

        im["lens"] = lens
        if plain and not im.get("tr"):
            im["tr"] = plain[:450]
        lens_count += 1

    return lens_count


def _has_crop_sibling(path):
    stem, _ = os.path.splitext(path)
    base_stem = re.sub(r"[-_](?:full|page)$", "", stem, flags=re.I)
    if glob.glob(glob.escape(base_stem) + "-crop*") or glob.glob(glob.escape(base_stem) + "_crop*"):
        return True
    prefix = base_stem + "-crop"
    return any(g.startswith(prefix) for g in archive()["listed"])


def caption_of(path, citation):
    """A plain title, a group and a year for a record image, and the translation in its sidecar note if the record
    was made in 1900 or earlier (later notes can name living people, so only their title is used)."""
    base = os.path.basename(path)
    stem_no_ext = os.path.splitext(base)[0]
    m = re.match(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?-?(.*)", base)
    yr = int(m.group(1)) if m else None
    rest = (m.group(4) if m else base).lower()
    group, word = next(((g, w) for pat, g, w in KINDS if re.search(pat, rest)), ("Other records", "Record"))
    title, tr = "", ""
    side = sidecar_of(path)
    if side:
        with open(side, encoding="utf-8") as f:
            text = f.read()
        h = re.search(r"(?m)^# (.+)$", text)
        if h:
            title = re.sub(r"[`*_]", "", h.group(1)).strip()
        if yr and yr <= 1900:
            tr = _extract_sidecar_translation(text)
    if not title:
        if re.match(r"\d{4} ", citation):
            title = ", ".join(x.strip() for x in citation.split(",")[:2])
        else:
            when = ""
            if m:
                mon = MONTH_NAMES[int(m.group(2)) - 1] + " " if m.group(2) and 1 <= int(m.group(2)) <= 12 else ""
                day = str(int(m.group(3))) + " " if m.group(3) and mon else ""
                when = ", " + day + mon + m.group(1)
            title = word + when
    # Distinguish tight entry crops from full register/census spreads so cards do not repeat identical titles.
    title = re.sub(r"\s*\(crop\)\s*$", " (close-up)", title, flags=re.I)
    crop_m = re.search(r"[-_]crop(?:[-_]([a-z0-9]+))?$", stem_no_ext, re.I)
    if crop_m and not re.search(r"\b(?:close-up|crop)\b", title, re.I):
        qual = crop_m.group(1)
        tag = f"{qual.lower()} close-up" if qual and not qual.isdigit() else "close-up"
        title = f"{title} ({tag})"
    elif not crop_m and not re.search(r"\b(?:full page|close-up|crop)\b", title, re.I):
        if re.search(r"[-_](?:full|page)$", stem_no_ext, re.I) or (side and _has_crop_sibling(path)):
            title = f"{title} (full page)"
    return {"title": title, "group": group, "yr": yr, "tr": tr}


def make_image(path, private, images, citation, pid):
    key = hashlib.sha1(path.encode()).hexdigest()[:12]
    if key not in images:
        outdir = os.path.join(PRIV if private else SITE, "img")
        os.makedirs(outdir, exist_ok=True)
        big, th = os.path.join(outdir, key + ".webp"), os.path.join(outdir, key + "_t.webp")
        here = os.path.exists(path)
        if not (os.path.exists(big) and os.path.exists(th) and (not here or os.path.getmtime(big) >= os.path.getmtime(path))):
            alt_dir = os.path.join(SITE if private else PRIV, "img")
            alt_big, alt_th = os.path.join(alt_dir, key + ".webp"), os.path.join(alt_dir, key + "_t.webp")
            if os.path.exists(alt_big) and os.path.exists(alt_th) and (not here or os.path.getmtime(alt_big) >= os.path.getmtime(path)):
                shutil.copy2(alt_big, big)
                shutil.copy2(alt_th, th)
        if not (os.path.exists(big) and os.path.exists(th) and (not here or os.path.getmtime(big) >= os.path.getmtime(path))):
            from PIL import Image
            src = path if here else fetch_image(path)
            if not src:
                _SKIPPED_ARCHIVE.add(path)
                return None
            try:
                im = Image.open(src)
                im = im.convert("RGB")
                im.thumbnail((2000, 2000))
                im.save(big, "WEBP", quality=80)
                im.thumbnail((360, 360))
                im.save(th, "WEBP", quality=70)
            except Exception as e:
                print("  image failed:", path, e)
                return None
            finally:
                if src != path:
                    os.remove(src)
        from PIL import Image
        with Image.open(big) as im:
            w, h = im.size
        cite_out = citation
        if re.search(r"\bMatricula\b", cite_out or "", re.I) and "CC BY-NC-ND" not in (cite_out or ""):
            cite_out = f"{cite_out} (image: Matricula Online, CC BY-NC-ND 2.0)"
        images[key] = {"src": ("pimg/" if private else "img/") + key + ".webp", "th": ("pimg/" if private else "img/") + key + "_t.webp",
                       "w": w, "h": h, "file": os.path.basename(path), "cite": cite_out, "people": [], **caption_of(path, citation)}
    if pid and pid not in images[key]["people"]:
        images[key]["people"].append(pid)
    return key


# ---------- stories ----------

def fold(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", s)


BIO_IDS_RE = re.compile(r"\s*\{([#@I0-9, \t]+)\}\s*$")
BIO_CITE_BRACKET_RE = re.compile(
    r"[ \t]*\[(?![^\]]+\]\()"
    r"(?:sources/[^\]\n]+|[A-Z]{2,12}|[^\]\n]*(?:\d|[-;/`])[^\]\n]*|[A-Z][A-Za-z0-9., ]*(?=\][ \t]*(?:[.;)](?:\s|$)|\n|$)))"
    r"\](?!\()"
)


def clean_biography_body(body):
    """Strip HTML comments, inline TODO lines, internal review banners, raw @I..@ IDs and bracketed source keys from biographies.md."""
    body = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    body = re.sub(r"\[([^\]]+)\]\((?:sources/|\.\./)[^)]*\)", r"\1", body)  # local links become plain text
    body = re.sub(r"(?m)^[ \t]*(?:[-*][ \t]+)?\*{0,2}TODO\b[^\n]*\n?", "", body)
    body = re.sub(
        r"(?m)^[ \t]*(?:Caution \([^)\n]*review\):|Draft additions by |Evidence update, )[^\n]*\n?",
        "",
        body,
    )
    body = re.sub(r"[ \t]*\*{0,2}\bTODO\b(?:\s*\([^)\n]*\))?\*{0,2}[,:][^\n]*", "", body)
    body = re.sub(r"[ \t]*\bSee `?open-questions\.md`?[^.\n]*\.?", "", body)
    body = re.sub(r"\b`?open-questions\.md`?\b", "the open research notes", body)
    body = re.sub(r"\b`?research-log(?:-\d{4}-\d{2})?\.md`?\b", "the research log", body)
    body = re.sub(r"\b`?tree\.ged`?\b", "the family tree", body)
    body = re.sub(r"\(\s*`?@[IF]\d+@`?\s*,\s*", "(", body)
    body = re.sub(r",\s*`?@[IF]\d+@`?\s*\)", ")", body)
    body = re.sub(r"[ \t]*\(\s*`?@[IF]\d+@`?(?:\s*(?:[-–,]|and|or|to)\s*`?@[IF]\d+@`?)*\s*\)", "", body)
    body = re.sub(r"[ \t]+`?@[IF]\d+@`?(?=\*+)", "", body)
    body = re.sub(r"`?@[IF]\d+@`?[ \t]*", "", body)
    body = BIO_CITE_BRACKET_RE.sub("", body)
    body = re.sub(r"[ \t]+([.,;:!?])", r"\1", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip()


def biography_sections(people, names, problems=None, path="biographies.md", idmap=None, restrict_ids=None):
    """Map sections of biographies.md to the people their headings name (or explicit {#I.. #I..} tags)."""
    if not path or not os.path.exists(path):
        return {}, []
    import markdown
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.split(r"(?m)^## Source keys\b", text, maxsplit=1)[0]
    if idmap:
        import join_trees
        text = join_trees.remap_person_ids(text, idmap)
    parts = re.split(r"(?m)^(#{2,4}) (.+)$", text)
    sections, unmatched = {}, []
    cand_pool = [pid for pid in names if restrict_ids is None or pid in restrict_ids]
    for i in range(1, len(parts) - 2, 3):
        level, raw_head, body = parts[i], parts[i + 1], parts[i + 2]
        if len(level) < 3:
            continue
        m_ids = BIO_IDS_RE.search(raw_head)
        head = raw_head[:m_ids.start()].strip() if m_ids else raw_head.strip()
        head = clean_biography_body(head)
        found = []
        if m_ids:
            for pid in re.findall(r"I\d+", m_ids.group(1)):
                if pid in people:
                    if pid not in found:
                        found.append(pid)
                elif problems is not None:
                    problems.append(f"{os.path.basename(path)}: no such person {pid} in {head}")
        else:
            for seg in re.split(r"\band\b|,? & ", head):
                m = re.match(r"\s*([^(,]+)", seg)
                if not m:
                    continue
                nm = fold(re.sub(r"\b(Sr|Jr|I{1,3})\b\.?", "", m.group(1))).split()
                if len(nm) < 2:
                    continue
                years = [int(y) for y in re.findall(r"\b(1[4-9]\d\d|20\d\d)\b", seg)]
                best = None
                for pid in cand_pool:
                    full = names[pid]
                    f = fold(full).split()
                    if not f or f[-1] != nm[-1] or f[0] != nm[0]:
                        continue
                    by = people[pid]["by"]
                    if years and by and abs(years[0] - by) > 3:
                        continue
                    best = pid if best is None else best
                if best and best not in found:
                    found.append(best)
            if not found and idmap:
                for pid in re.findall(r"@(I\d+)@", body):
                    if pid in people and (restrict_ids is None or pid in restrict_ids) and pid not in found:
                        found.append(pid)
                    if len(found) >= 8:
                        break
        if not found:
            unmatched.append(head)
            continue
        cleaned = clean_biography_body(body)
        if not cleaned:
            continue
        rendered = _sanitize_rendered_html(markdown.markdown(cleaned, extensions=["sane_lists"]))
        for pid in found:
            sections.setdefault(pid, []).append({"head": head, "html": rendered})
    return sections, unmatched


# ---------- story chapters (stage 4) ----------

STEP_RE = re.compile(r"^\{\{(step|note)([^}]*)\}\}\s*$", re.M)


def _clean_story_source_note(c, names_map, living_set):
    c = re.sub(r"TODO:.*?(?=(?:\s+[A-Z][a-z]+:)|$)", "", c or "", flags=re.S)
    c = re.sub(r"\bTODO\b[^.\n]*\.?", "", c, flags=re.I)
    c = re.sub(
        r"`?@(I\d+)@`?",
        lambda m: (names_map.get(m.group(1)) or "a relative") if m.group(1) not in living_set else "a living relative",
        c,
    )
    c = re.sub(r"\bon the family `?@?F\d+@?`?\b", "on the family record", c)
    c = re.sub(r"`?@F\d+@`?", "", c)
    c = BIO_CITE_BRACKET_RE.sub("", c)
    c = re.sub(r"\b`?tree\.ged`?\b", "the family tree", c)
    c = re.sub(r"\b`?open-questions\.md`?\b", "the open research notes", c)
    c = re.sub(r"\b`?research-log(?:-\d{4}-\d{2})?\.md`?\b", "the research log", c)
    c = re.sub(r"\b(?:claude-sub-\d+|gemini-[a-z0-9-]+)\b", "", c, flags=re.I)
    c = re.sub(r"[ \t]+([.,;:!?])", r"\1", c)
    return re.sub(r"\s+", " ", c).strip()


def read_stories(people, living, places_raw, stories_dir="stories", idmap=None, names=None):
    """Parse stories/*.md: front matter, then sections each opened by {{step place="..." year=... person=I.. zoom=..}}
    or {{note}}. HTML comments become a collapsed 'About the sources' note, without their TODO sentences."""
    if not stories_dir or not os.path.isdir(stories_dir):
        return [], []
    import markdown
    names_map = names if names is not None else {k: (p["names"][0] if p.get("names") else "") for k, p in people.items()}
    out, problems = [], []
    for path in sorted(glob.glob(os.path.join(stories_dir, "*.md"))):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if idmap:
            import join_trees
            text = join_trees.remap_person_ids(text, idmap)
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        meta = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M)) if m else {}
        body = text[m.end():] if m else text
        parts = STEP_RE.split(body)
        steps = []
        for i in range(1, len(parts) - 2, 3):
            kind, md = parts[i], parts[i + 2]
            attrs = {k: a or b for k, a, b in re.findall(r'(\w+)=(?:"([^"]*)"|(\S+))', parts[i + 1])}
            notes = []
            for c in re.findall(r"<!--(.*?)-->", md, re.S):
                c = _clean_story_source_note(c, names_map, living)
                if c:
                    notes.append(c)
            md = clean_biography_body(md)
            step = {"kind": kind, "html": _sanitize_rendered_html(markdown.markdown(md)),
                    "src": _sanitize_rendered_html(markdown.markdown(" ".join(notes))) if notes else ""}
            if kind == "step":
                pl, pid = attrs.get("place", ""), attrs.get("person", "")
                r = places_raw.get(pl)
                if not r or r.get("precision") != "place":
                    problems.append(f"{path}: place not on the map: {pl}")
                else:
                    step.update(place=pl, lat=r["lat"], lon=r["lon"], name=r.get("label") or short_place(pl))
                if pid and pid not in people:
                    problems.append(f"{path}: no such person {pid}")
                elif pid in living:
                    raise SystemExit(f"{path}: {pid} is living and may not appear in a story step")
                step.update(person=pid, year=float(attrs.get("year", 0)) or None, zoom=int(attrs.get("zoom", 8)))
            steps.append(step)
        slug = re.sub(r"^\d+-", "", os.path.basename(path)[:-3])
        ppl = [p.strip("@") for p in meta.get("people", "").split() if p.strip("@")]
        for pid in ppl:
            if pid in living:
                raise SystemExit(f"{path}: {pid} is living and may not appear in story people")
        out.append({"slug": slug, "title": meta.get("title", slug), "subtitle": meta.get("subtitle", ""),
                    "line": meta.get("line", ""), "people": ppl, "steps": steps})
    return out, problems


# ---------- whose point of view ----------
# biographies.md and stories/ are written from the project's root person ("Ryan's 9th great-grandparents on his father's
# father's side"), but every page of the site speaks to the person reading it (Ryan, 23 November 2026). Each such phrase is
# wrapped in <span class="vrel"> naming the person it is about, and the page rewrites it for the reader ("your 10th
# great-grandparents on your father's father's side"), or, for a reader who does not descend from that person, for the
# site's root person by name. A phrase the build cannot tie to one person is left as written and listed in the report.

PERSP_GEN = r"(?:(?P<n>\d+)(?:st|nd|rd|th|x) great-|(?P<gr>(?:great-)+))?(?P<w>(?:grand)?(?:father|mother|parent)s?)"
PERSP_ANC = r"(?:(?:paternal|maternal)(?:-(?:paternal|maternal))* )?(?P<anc>ancestors?)"
PERSP_SIDE = r"(?P<side> on (?:his|her|their) (?:(?:father|mother)['\u2019]s )+side)?"


def mark_perspective(sections, chapters, people, graph, names, writer):
    first = (names.get(writer) or "").split(" ")[0]
    if not first:
        return []
    pat = re.compile(rf"\b{re.escape(first)}['\u2019]s (?:{PERSP_GEN}|{PERSP_ANC}){PERSP_SIDE}(?![\w-])")
    # Every generation at which each ancestor stands above the writer (more than one where cousins married).
    depths, layer, d = {}, {writer}, 0
    while layer and d < 60:
        for x in layer:
            depths.setdefault(x, set()).add(d)
        layer, d = {p for x in layer for p in graph[x]["p"]}, d + 1
    left = []

    def words(s):
        return set(fold(re.sub(r"<[^>]+>", " ", s)).split())

    def _name_tokens(x):
        raw = re.sub(r"\b(?:Sr|Jr|II|III|IV)\b\.?", "", names.get(x) or "", flags=re.I)
        return fold(raw).split()

    def named(x, window, whole):
        t = _name_tokens(x)
        return bool(t) and t[0] in window and (t[-1] in window or t[-1] in whole)

    def mark(html, subjects, where, extra=()):
        whole = words(html)
        near = {y for x in subjects if x in graph for y in graph[x]["p"] + graph[x]["c"] + graph[x]["s"]}

        def one(m):
            if m.group("anc"):
                cands, w, side = [x for x in depths if x != writer], m.group("anc"), 0
            else:
                g = int(m.group("n")) + 2 if m.group("n") else m.group("gr").count("great-") + 2 if m.group("gr") else 0
                w = m.group("w")
                g = g or (2 if w.startswith("grand") else 1)
                sx = "M" if "father" in w else "F" if "mother" in w else None
                cands = [x for x in depths if g in depths[x] and (not sx or people[x]["sex"] == sx)]
                side = len(re.findall(r"(?:father|mother)['\u2019]s", m.group("side") or ""))
            # The sentence the phrase is in and the next one, as words.
            a = max(html.rfind(". ", 0, m.start()), html.rfind(">", 0, m.start()), 0)
            b = html.find(". ", m.end())
            b = html.find(". ", b + 2) if b >= 0 else -1
            window = words(html[a:b if b >= 0 else len(html)])
            pre_clause = html[a:m.start()].lower()
            named_other = [x for x in cands if x not in subjects and named(x, window, whole)]
            if "another of" in pre_clause and named_other:
                reps = named_other
            else:
                reps = ([x for x in subjects if x in cands] or [x for x in cands if named(x, window, whole)]
                        or [x for x in cands if x in near] or [x for x in extra if x in cands])
            if not reps:
                left.append(f"{where}: {m.group(0)}")
                return m.group(0)
            if w.endswith("s") and len(reps) == 1 and reps[0] in graph:
                for sp_id in graph[reps[0]]["s"]:
                    if sp_id in cands and sp_id not in reps:
                        reps.append(sp_id)
                        break
            reps = reps[:2 if w.endswith("s") else 1]
            start = html[:m.start()].rstrip()
            cap = not start or start.endswith((">", ".", ":", ";")) and not start.endswith("</strong>")
            return (f'<span class="vrel" data-k="{" ".join(reps)}" data-w="{w}" data-side="{side}"'
                    f'{" data-cap" if cap else ""}>{m.group(0)}</span>')
        return pat.sub(one, html)

    by_head = {}
    for pid, secs in sections.items():
        for s in secs:
            by_head.setdefault((s["head"], s["html"]), []).append(pid)
    done = {}
    for (head, h), pids in by_head.items():
        done[(head, h)] = mark(h, pids, f"biographies.md, {head}")
    for secs in sections.values():
        for s in secs:
            s["html"] = done[(s["head"], s["html"])]
    for ch in chapters:
        for st in ch["steps"]:
            one = [st["person"].strip("@")] if st.get("person") else []
            st["html"] = mark(st["html"], one, f"stories, {ch['slug']}", [x.strip("@") for x in ch["people"]])
    # Mentions of the writer by name that are not a relationship ("two of Ryan's lines"), for the report.
    # Ryan as the person who remembered or reported something ("[Ryan]", "Ryan says") is a source, not a point of view.
    bare = re.compile(rf"[^.>]{{0,60}}(?<!\[)\b{re.escape(first)}\b(?!\]|['\u2019]s (?:own|decision|request|rule|approval|memory|family|Ancestry|research|tree)"
                      r"| (?:says|said|reports|reported|remembers|remembered|recalls|recalled)\b)[^.<]{0,60}")
    texts = [(f"biographies.md, {hd}", h) for (hd, _), h in done.items()] + [(f"stories, {c['slug']}", s["html"]) for c in chapters for s in c["steps"]]
    for where, h in texts:
        for m in bare.finditer(re.sub(r'<span class="vrel"[^>]*>.*?</span>', "", h)):
            left.append(f"{where}: {m.group(0).strip()}")
    return sorted(set(left))


# ---------- one-sentence summaries ----------

def date_phrase(d):
    """A GEDCOM date as words that keep its certainty: 'on 12 May 1765', 'in July 1839', 'about 1580', 'before 1700'."""
    d = (d or "").strip()
    if not d:
        return ""
    def words(x):
        m = re.fullmatch(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})(?:/(\d{2,4}))?", x.strip())
        if not m:
            return None
        mon = MONTH_NAMES[MONTHS[m.group(2)]] if m.group(2) in MONTHS else ""
        yr = f"{m.group(3)}/{m.group(4)}" if m.group(4) else m.group(3)
        return " ".join(x for x in (str(int(m.group(1))) if m.group(1) and mon else "", mon, yr) if x)
    m = re.fullmatch(r"(ABT|EST|CAL|BEF|AFT) (.+)", d)
    if m and words(m.group(2)):
        return {"ABT": "about ", "EST": "about ", "CAL": "about ", "BEF": "before ", "AFT": "after "}[m.group(1)] + words(m.group(2))
    m = re.fullmatch(r"BET (.+) AND (.+)", d)
    if m and words(m.group(1)) and words(m.group(2)):
        return f"between {words(m.group(1))} and {words(m.group(2))}"
    w = words(d)
    if not w:
        return ""
    return ("on " if re.match(r"\d{1,2} [A-Z]", w) else "in ") + w


def place_phrase(p):
    parts = [x.strip() for x in short_place(p).split(",") if x.strip()]
    if len(parts) <= 2:
        return ", ".join(parts)
    if parts[-1] in ("Germany", "France"):
        if len(parts) == 3:
            return ", ".join(parts)
        if not SUB_OR_ADMIN.search(parts[1]):
            return f"{parts[0]}, {parts[1]}, {parts[-1]}"
        return f"{parts[0]}, {parts[-2]}, {parts[-1]}"
    if (len(parts) >= 4 or SITE_LEAD.search(parts[0])) and not SUB_OR_ADMIN.search(parts[1]):
        return f"{parts[0]}, {parts[1]}, {parts[-1]}"
    return f"{parts[0]}, {parts[-1]}"


def year_qual(events, labels):
    """Qualifier prefix ('about ', 'before ', 'after ') when a vital year is not exact."""
    e = next((ev for lab in labels for ev in events if ev.get("label") == lab and ev.get("date")), None)
    d = (e.get("date") or "").strip() if e else ""
    if d.startswith(("ABT ", "EST ", "CAL ", "BET ")):
        return "about "
    if d.startswith("BEF "):
        return "before "
    if d.startswith("AFT "):
        return "after "
    return ""


def vital_upper_year(events, labels):
    """Upper year bound when a vital date is a BET ... AND ... range."""
    e = next((ev for lab in labels for ev in events if ev.get("label") == lab and ev.get("date")), None)
    d = (e.get("date") or "").strip() if e else ""
    m = re.match(r"^BET\s+(.+?)\s+AND\s+(.+)$", d, re.I)
    if not m:
        return None
    y1, y2 = sort_year(m.group(1)), sort_year(m.group(2))
    if y1 and y2 and int(y2) > int(y1):
        return int(y2)
    return None


def hedge(e):
    """A word of caution taken from the fact's Evidence note, so the summary is no surer than the tree."""
    ev = next((n for n in e.get("notes", []) if n.startswith("Evidence:")), "").lower()
    lvl = ev[len("evidence:"):].strip()
    if lvl.startswith(("lead", "inferred, possible", "source not recorded")):
        return "possibly "
    if lvl.startswith(("inferred, probable", "conflict")):
        return "probably "
    if lvl.startswith(("secondary", "attributed")):
        return "reportedly "
    return ""


def intro_of(k, p, people, fams, names, living):
    """One sentence built only from facts in the tree: occupation, birth, marriage, children, death."""
    evs = [e for e in p["events"] if e["tag"] not in SKIP_TAGS]
    first = lambda *labels: next((e for lab in labels for e in evs if e.get("label") == lab and (e.get("date") or e.get("place"))), None)
    bits = []
    b = first("Born") or first("Christened", "Baptized")
    if b:
        verb = "born" if b["label"] == "Born" else "baptized"
        bits.append(" ".join(x for x in (hedge(b) + verb, date_phrase(b.get("date")), "in " + place_phrase(b["place"]) if b.get("place") else "") if x))
    im = first("Immigrated", "Emigrated")
    if im and date_phrase(im.get("date")):
        bits.append(f"{hedge(im)}{'emigrated' if im['label'] == 'Emigrated' else 'came to America'} {date_phrase(im['date'])}"
                    if "USA" in (im.get("place") or "USA") else f"{hedge(im)}emigrated {date_phrase(im['date'])}")
    est_kids, hyp_kids = 0, 0
    for f in p["fams"]:
        fam = fams[f]
        for ch_id in fam["chil"]:
            if people.get(ch_id, {}).get("link") == "hypothesis":
                hyp_kids += 1
            else:
                est_kids += 1
        sp = fam["wife"] if fam["husb"] == k else fam["husb"]
        mar = next((e for e in fam["events"] if e.get("label") == "Married"), None)
        if sp and sp not in living and names.get(sp) and not any(x.startswith("married") or " married" in x for x in bits):
            when = date_phrase(mar.get("date")) if mar else ""
            when = re.sub(r"^on \d{1,2} \w+ ", "in ", when)
            bits.append(f"{hedge(mar) if mar else ''}married {names[sp]}" + (" " + when if when else ""))
    role_word = "father" if p["sex"] == "M" else "mother" if p["sex"] == "F" else "parent"
    if est_kids:
        bits.append(f"{role_word} of {'one child' if est_kids == 1 else f'{est_kids} children'} in the tree")
    elif hyp_kids:
        bits.append(f"possible {role_word} of {'one child' if hyp_kids == 1 else f'{hyp_kids} children'} in the tree")
    d = first("Died") or first("Buried")
    if d and k not in living:
        verb = "died" if d["label"] == "Died" else "buried"
        age = f", aged about {p['dy'] - p['by']}" if p["by"] and p["dy"] and 0 < p["dy"] - p["by"] < 111 and d["label"] == "Died" else ""
        bits.append(" ".join(x for x in (hedge(d) + verb, date_phrase(d.get("date")), "in " + place_phrase(d["place"]) if d.get("place") else "") if x) + age)
    if not bits:
        return ""
    occ_ev = next((e for e in evs if e.get("label") == "Occupation" and e.get("val") and len(e["val"]) <= 60), None)
    occ = ""
    if occ_ev:
        occ_h = hedge(occ_ev)
        raw_occ = occ_ev["val"].rstrip(".")
        occ = (occ_h + raw_occ[0].lower() + raw_occ[1:]) if occ_h else raw_occ
        occ = occ[0].upper() + occ[1:] + ". "
    text = "; ".join(bits)
    text = text[0].upper() + text[1:] + "."
    return occ + text


# ---------- main build ----------

def event_of(e, by, keep_notes):
    y = sort_year(e.get("date"))
    y2 = span_end_year(e.get("date"), e.get("tag", ""), e.get("label", ""))
    val = e["val"] if e["val"] not in ("", "Y") else ""
    out = {"t": e["label"], "d": pretty_date(e.get("date")), "y": y, "pl": short_place(e.get("place")),
           "pk": e.get("place") or "", "tx": val}
    if y2:
        out["y2"] = y2
    if y and by and y - by >= 1:
        out["age"] = int(y - by)
    if keep_notes:
        notes = e.get("notes", [])
        ev = next((n for n in notes if n.startswith("Evidence:")), "")
        out["ev"] = ev
        out["nt"] = [n for n in notes if not n.startswith("Evidence:")]
        out["src"] = e.get("sources", [])
    return out


def use_joined_trees():
    """Build from tree.ged plus the joined_trees files, written to a temporary file that is removed at exit."""
    if not SITE_CONF["joined_trees"]:
        return
    import atexit
    import tempfile
    import join_trees
    with open(cfg.TREE, encoding="utf-8") as f:
        text = join_trees.join_all(f.read(), SITE_CONF["joined_trees"], cfg.PROJECT_DIR)
    fd, path = tempfile.mkstemp(prefix="site-tree-", suffix=".ged")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    atexit.register(os.remove, path)
    cfg.TREE = path


MODERN_CENSUS_RE = re.compile(r"\b19[345]0\b[^;\n]{0,60}\bcensus\b|\bcensus\b[^;\n]{0,60}\b19[345]0\b", re.I)
STREET_NUM_PREFIX_RE = re.compile(r"^\d+[A-Za-z0-9/.-]*\s+[^,]+,\s*")


def _strip_street_prefix(pl):
    if not pl:
        return ""
    stripped = STREET_NUM_PREFIX_RE.sub("", pl)
    return stripped if stripped and "," in stripped else pl


def _write_json_with_gz(path, data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as f:
        f.write(raw)
    with gzip.open(path + ".gz", "wb", compresslevel=6) as gz:
        gz.write(raw)
    return hashlib.sha1(raw).hexdigest()[:10]


def main():
    global RIGHTS, EXTRA_SOURCE_DIRS
    os.chdir(cfg.PROJECT_DIR)
    RIGHTS = read_json(os.path.join(SRC, "rights.json"), {"show": [], "never": []})
    EXTRA_SOURCE_DIRS = [
        entry["sources_dir"]
        for entry in (SITE_CONF.get("joined_trees") or [])
        if entry.get("sources_dir")
    ]
    joined_specs = []
    if SITE_CONF["joined_trees"]:
        import join_trees
        for idx, entry in enumerate(SITE_CONF["joined_trees"]):
            jfile = os.path.join(cfg.PROJECT_DIR, entry["file"])
            if os.path.exists(jfile):
                with open(jfile, encoding="utf-8-sig") as f:
                    extra_txt = f.read()
                idmap = join_trees.build_id_map(
                    extra_txt,
                    entry.get("same_people"),
                    entry.get("same_families"),
                    entry.get("offset", 1000000 * (idx + 1)),
                )
                joined_specs.append((entry, idmap))
    use_joined_trees()
    root = (SITE_CONF["root"] or cfg.ROOT).strip("@")
    people, fams = livingmod.load()
    if root not in people:
        raise SystemExit(f"build_site: root person @{root}@ is missing from the tree")
    living, unknown, est = livingmod.possibly_living(people, fams)
    living = set(living) | set(unknown)
    sname = surnames()
    names = {k: p["names"][0] if p["names"] else "" for k, p in people.items()}

    def _is_divorced_fam(fid):
        return any(ev.get("tag") == "DIV" or ev.get("label") == "Divorced" for ev in fams[fid]["events"])

    graph = {}
    for k, p in people.items():
        par, kids, sp = [], [], []
        for f in p["famc"]:
            par += [x for x in (fams[f]["husb"], fams[f]["wife"]) if x]
        for f in p["fams"]:
            kids += fams[f]["chil"]
            if not _is_divorced_fam(f):
                sp += [x for x in (fams[f]["husb"], fams[f]["wife"]) if x and x != k]
        graph[k] = {"p": par, "c": kids, "s": sp}

    def living_desc(k, depth):
        out = set()
        for c in graph[k]["c"]:
            if c in living:
                out.add(c)
            if depth > 1:
                out |= living_desc(c, depth - 1)
        return out

    # A deceased person is 'recent' (rc=1) when they have a living child, grandchild, parent, active spouse,
    # or sibling, or were born after the project's living cutoff.
    audience = {}
    recent = set()
    for k, p in people.items():
        if k in living:
            continue
        dq_k = year_qual(p["events"], ("Died", "Buried")) if p.get("dy") else ""
        dy_upper = (vital_upper_year(p["events"], ("Died", "Buried")) or p["dy"]) if p.get("dy") else None
        if dy_upper and dy_upper <= livingmod.CUTOFF and not dq_k.startswith("after"):
            continue
        lv_rel = set(living_desc(k, 2))
        lv_rel |= {pid for pid in graph[k]["p"] if pid in living}
        lv_rel |= {sid for sid in graph[k]["s"] if sid in living}
        for pid in graph[k]["p"]:
            lv_rel |= {sib for sib in graph[pid]["c"] if sib != k and sib in living}
        eff_by = p.get("by") or ((est.get(k) or [0])[0])
        is_post_cutoff = bool((eff_by or 0) > livingmod.CUTOFF)
        if lv_rel or is_post_cutoff:
            if not lv_rel:
                # Fall back to living nieces/nephews/cousins descending from parents or grandparents.
                anc2 = set(graph[k]["p"]) | {gp for pid in graph[k]["p"] for gp in graph[pid]["p"]}
                for aid in anc2:
                    lv_rel |= living_desc(aid, 3)
            recent.add(k)
            if lv_rel:
                audience[k] = sorted(lv_rel)

    # Build non-living multi-token subsequences so living names like 'Louis Houlette' do not collide with
    # 18th-century ancestors like 'Louis Gabriel Houlette', and ignore single-word given-name-only stubs.
    non_living_phrases = set()
    for k, p in people.items():
        if k in living:
            continue
        for raw_nm in p.get("names") or []:
            clean_nm = re.sub(r"\b(?:Sr|Jr|II|III|IV)\b\.?", "", raw_nm, flags=re.I).strip().lower()
            clean_nm = re.sub(r"\s+", " ", clean_nm)
            if not clean_nm:
                continue
            non_living_phrases.add(clean_nm)
            toks = clean_nm.split()
            if len(toks) >= 3:
                non_living_phrases.add(f"{toks[0]} {toks[-1]}")
                non_living_phrases.add(f"{toks[0]} {toks[1]}")
                non_living_phrases.add(f"{toks[-2]} {toks[-1]}")

    living_name_to_ids = {}
    for k in living:
        for raw_nm in (people[k].get("names") or []):
            nm_s = re.sub(r"\s+", " ", raw_nm.strip())
            if len(nm_s) <= 3 or len(nm_s.split()) < 2:
                continue
            if nm_s.lower() in non_living_phrases:
                continue
            living_name_to_ids.setdefault(nm_s, set()).add(k)
    living_only_names = sorted(living_name_to_ids)
    living_name_pats = [(re.compile(rf"\b{re.escape(lnm)}\b", re.I), lnm, living_name_to_ids[lnm]) for lnm in living_only_names]

    def _living_ids_in_text(txt, ignore_attribution=False):
        if not txt:
            return set()
        probe = txt
        if ignore_attribution:
            probe = re.sub(r"Researched by [A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ .'-]+", "", probe)
            probe = re.sub(r"[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ .'-]+['\u2019]s (?:research(?:ed)? (?:repository|tree|notes|biographies|narrative)|[A-Za-z -]+ dossier)", "", probe)
            probe = re.sub(r"[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ .'-]+,\s*statements in chat,\s*202\d", "", probe)
            probe = re.sub(r"\((?:Ryan|Laura|[A-Z][a-z]+),\s*\d{1,2}\s+[A-Z][a-z]+\s+202\d[^)]*\)", "", probe)
            probe = re.sub(r"Family knowledge,\s*[A-Z][A-Za-z .'-]+,\s*\d{1,2}\s+[A-Z][a-z]+\s+202\d", "Family knowledge", probe)
        hits = set()
        for pat_re, _lnm, lids in living_name_pats:
            if pat_re.search(probe):
                hits |= lids
        for raw_id in re.findall(r"@(I\d+)@", probe):
            if raw_id in living:
                hits.add(raw_id)
        return hits

    required_living = {}
    image_required_living = {}

    places_raw = read_json(os.path.join(SRC, "places.json"), {})
    for entry, _ in joined_specs:
        if entry.get("places_overrides"):
            for k, v in read_json(entry["places_overrides"], {}).items():
                if not k.startswith("_") and isinstance(v, dict):
                    places_raw[k] = dict(places_raw.get(k, {}), **v)
    for k, v in read_json(os.path.join(SRC, "places-overrides.json"), {}).items():
        if not k.startswith("_"):
            places_raw[k] = dict(places_raw.get(k, {}), **v)
    chapters, story_problems = read_stories(people, living, places_raw)
    stories, unmatched = biography_sections(people, names, story_problems)
    persp_left = mark_perspective(stories, chapters, people, graph, names, cfg.ROOT.strip("@"))
    for entry, idmap in joined_specs:
        j_restrict = {v for k_id, v in idmap.items() if k_id.startswith("I")}
        j_writer = (entry.get("writer") or "").strip("@") or idmap.get("I1") or ""
        j_secs, j_unmatched = {}, []
        if entry.get("biographies"):
            j_secs, j_unmatched = biography_sections(
                people, names, story_problems, path=entry["biographies"], idmap=idmap, restrict_ids=j_restrict
            )
            unmatched.extend(j_unmatched)
        j_chaps, j_probs = [], []
        if entry.get("stories_dir"):
            j_chaps, j_probs = read_stories(people, living, places_raw, stories_dir=entry["stories_dir"], idmap=idmap)
            story_problems.extend(j_probs)
        if (j_secs or j_chaps) and j_writer and j_writer in people:
            persp_left.extend(mark_perspective(j_secs, j_chaps, people, graph, names, j_writer))
        for pid, sec_list in j_secs.items():
            stories.setdefault(pid, []).extend(sec_list)
        existing_slugs = {c["slug"] for c in chapters}
        for ch in j_chaps:
            if ch["slug"] in existing_slugs:
                ch["slug"] = f"joined-{ch['slug']}"
            existing_slugs.add(ch["slug"])
            chapters.append(ch)

    for d in (SITE, PRIV):
        os.makedirs(d, exist_ok=True)
    pub_people, priv_people, pub_imgs, priv_imgs = {}, {}, {}, {}
    used_places = set()

    # Pre-pass: classify every cited image path once so shared recent/living/1930-1950 census scans
    # are never dual-published in both public.json and private.json.
    priv_image_paths = set()
    for k, p in people.items():
        is_priv_person = k in living or k in recent
        for e in p["events"]:
            if e["tag"] in SKIP_TAGS or (e["tag"] == "EVEN" and e.get("label") == "Archival Extinction"):
                continue
            for c in e.get("sources", []):
                if not allowed(c):
                    continue
                is_mod_census = bool(MODERN_CENSUS_RE.search(c))
                for f in files_in(c):
                    if is_priv_person or is_mod_census or bool(MODERN_CENSUS_RE.search(os.path.basename(f))):
                        priv_image_paths.add(f)

    for k, p in people.items():
        if k in living:
            pub_people[k] = {"lv": 1, "sx": p["sex"], "famc": p["famc"], "fams": p["fams"]}
        is_private = k in living or k in recent
        evs_pub, evs_priv = [], []
        imgs_pub, imgs_priv = [], []
        ev_req_living = set()
        for e in p["events"]:
            if e["tag"] in SKIP_TAGS or e["tag"] == "EVEN" and e.get("label") == "Archival Extinction":
                continue
            evs_priv.append(event_of(e, p["by"], True))
            ev_pub = event_of(e, p["by"], not is_private)
            if k in recent and ev_pub.get("pk"):
                clean_pk = _strip_street_prefix(ev_pub["pk"])
                ev_pub["pk"] = clean_pk
                ev_pub["pl"] = short_place(clean_pk)
            elif not is_private:
                ev_blob = " ".join([ev_pub.get("ev", ""), *(ev_pub.get("nt") or []), *(ev_pub.get("src") or [])])
                lids = _living_ids_in_text(ev_blob, ignore_attribution=True)
                if lids:
                    ev_req_living |= lids
                    ev_pub.pop("ev", None)
                    ev_pub.pop("nt", None)
                    ev_pub.pop("src", None)
            evs_pub.append(ev_pub)
            if k not in living and ev_pub.get("pk"):
                used_places.add(ev_pub["pk"])
            for c in e.get("sources", []):
                if not allowed(c):
                    continue
                for f in files_in(c):
                    priv_img = is_private or (f in priv_image_paths)
                    key = make_image(f, bool(priv_img), priv_imgs if priv_img else pub_imgs, c, k)
                    if key:
                        (imgs_priv if priv_img else imgs_pub).append(key)
        for x in (evs_pub, evs_priv):
            x.sort(key=lambda e: (e["y"] is None, e["y"] or 0))
        notes = [e["val"] for e in p["events"] if e["tag"] == "NOTE"]
        rec = {"n": names[k], "sn": sname.get(k, ""), "alt": p["names"][1:], "sx": p["sex"], "by": p["by"], "dy": p["dy"],
               "est": None if p["by"] else (est.get(k) or [None])[0], "famc": p["famc"], "fams": p["fams"],
               "link": p["link"], "regions": sorted({r for e in p["events"] for r in regions(e.get("place"))})}
        bq = year_qual(p["events"], ("Born", "Christened", "Baptized")) if p["by"] else ""
        dq = year_qual(p["events"], ("Died", "Buried")) if p["dy"] else ""
        by2 = vital_upper_year(p["events"], ("Born", "Christened", "Baptized")) if p["by"] else None
        dy2 = vital_upper_year(p["events"], ("Died", "Buried")) if p["dy"] else None
        if bq:
            rec["bq"] = bq
        if dq:
            rec["dq"] = dq
        if by2:
            rec["by2"] = by2
        if dy2:
            rec["dy2"] = dy2
        story = stories.get(k, [])
        rec["intro"] = intro_of(k, p, people, fams, names, living)
        if k in living:
            priv_people[k] = dict(rec, lv=1, ev=evs_priv, story=story, notes=notes, img=sorted(set(imgs_priv + imgs_pub)))
            continue
        pub_story, priv_only_story = [], []
        story_req_living = set()
        if k not in recent and story:
            for sec in story:
                lids = _living_ids_in_text((sec.get("head", "") + " " + sec.get("html", "")), ignore_attribution=True)
                if lids:
                    priv_only_story.append(sec)
                    story_req_living |= lids
                else:
                    pub_story.append(sec)
        pub_notes, priv_only_notes = [], []
        note_req_living = set()
        if k not in recent and notes:
            for nt in notes:
                lids = _living_ids_in_text(nt, ignore_attribution=True)
                if lids:
                    priv_only_notes.append(nt)
                    note_req_living |= lids
                else:
                    pub_notes.append(nt)
        pub_people[k] = dict(rec, ev=evs_pub, img=sorted(set(imgs_pub)),
                             story=[] if k in recent else pub_story, notes=[] if k in recent else pub_notes, rc=1 if k in recent else 0)
        all_req_lv = ev_req_living | story_req_living | note_req_living
        if k in recent:
            priv_people[k] = {"ev": evs_priv, "story": story, "notes": notes, "img": sorted(set(imgs_pub + imgs_priv))}
        elif imgs_priv or priv_only_story or priv_only_notes or ev_req_living:
            priv_entry = {}
            if imgs_priv:
                priv_entry["img"] = sorted(set(imgs_pub + imgs_priv))
            if priv_only_story:
                priv_entry["story"] = story
            if priv_only_notes:
                priv_entry["notes"] = notes
            if ev_req_living:
                priv_entry["ev"] = evs_priv
            priv_people[k] = priv_entry
            audience[k] = sorted(set(audience.get(k, [])) | living_desc(k, 25) | all_req_lv)
            if all_req_lv:
                required_living[k] = sorted(all_req_lv)

    pub_fams, priv_fams = {}, {}
    for f, fam in fams.items():
        members = [x for x in (fam["husb"], fam["wife"]) if x]
        has_living = any(x in living for x in members)
        has_recent = any(x in recent for x in members)
        evs = []
        for e in fam["events"]:
            if e["tag"] in SKIP_TAGS:
                continue
            ev_f = event_of(e, None, not has_living and not has_recent)
            if has_recent and ev_f.get("pk"):
                clean_pk = _strip_street_prefix(ev_f["pk"])
                ev_f["pk"] = clean_pk
                ev_f["pl"] = short_place(clean_pk)
            elif not has_living and not has_recent:
                f_blob = " ".join([ev_f.get("ev", ""), *(ev_f.get("nt") or []), *(ev_f.get("src") or [])])
                if _living_ids_in_text(f_blob, ignore_attribution=True):
                    ev_f.pop("ev", None)
                    ev_f.pop("nt", None)
                    ev_f.pop("src", None)
            evs.append(ev_f)
            if not has_living and ev_f.get("pk"):
                used_places.add(ev_f["pk"])
        pub_fams[f] = {"h": fam["husb"], "w": fam["wife"], "c": fam["chil"], "ev": [] if has_living else evs}
        if has_living:
            priv_fams[f] = {"ev": [event_of(e, None, True) for e in fam["events"] if e["tag"] not in SKIP_TAGS]}

    places = {}
    for pl in used_places:
        r = places_raw.get(pl)
        if r and r.get("precision") == "place":
            places[pl] = {"lat": r["lat"], "lon": r["lon"], "name": short_place(r.get("label") or pl),
                          "approx": bool(r.get("dropped")) or bool(r.get("approx"))}

    # Lines to follow on the journey view: per surname, the earliest direct ancestor.
    anc, stack = {}, [(root, 0)]
    while stack:
        k, g = stack.pop()
        for par in graph[k]["p"]:
            if par not in anc:
                anc[par] = g + 1
                stack.append((par, g + 1))
    def eff_year(k, seen=()):
        if people[k]["by"]:
            return people[k]["by"]
        if est.get(k) and est[k][0]:
            return est[k][0]
        ev_ys = [sort_year(e.get("date")) for e in people[k]["events"] if e["tag"] not in SKIP_TAGS]
        ev_ys = [int(y) for y in ev_ys if y]
        if ev_ys:
            return min(ev_ys) - 25
        if k in seen:
            return None
        kid_ys = [eff_year(c, (*seen, k)) for c in graph[k]["c"] if c in people]
        kid_ys = [y for y in kid_ys if y]
        return min(kid_ys) - 30 if kid_ys else None

    by_sn = {}
    for k in anc:
        s = sname.get(k)
        if s and eff_year(k):
            by_sn.setdefault(s, []).append(k)
    lines = []
    for s, ks in by_sn.items():
        if len(ks) < 2:
            continue
        founder = min(ks, key=eff_year)
        chain, cur = [founder], founder
        while cur != root:
            nxt = next((c for c in graph[cur]["c"] if c == root or c in anc), None)
            if not nxt:
                break
            chain.append(nxt)
            cur = nxt
        chain = [c for c in chain if c not in living]
        lines.append({"sn": s, "founder": founder, "chain": chain, "gens": len(ks)})
    lines.sort(key=lambda l: (-l["gens"], eff_year(l["founder"])))

    history = read_json(os.path.join(SRC, "history-events.json"), {}).get("events", [])

    def _map_pid(raw_pid, idmap):
        s = str(raw_pid or "").strip("@")
        return idmap.get(s, s) if idmap else s

    def _map_pids(raw_pids, idmap):
        return [_map_pid(p, idmap) for p in (raw_pids or [])]

    def _dedup_slug(item_copy, seen_slugs):
        sl = item_copy.get("slug")
        if sl:
            if sl in seen_slugs:
                base = sl
                sl = f"joined-{base}"
                n = 2
                while sl in seen_slugs:
                    sl = f"joined-{base}-{n}"
                    n += 1
                item_copy["slug"] = sl
            seen_slugs.add(sl)
        return item_copy

    # Military service routes (site-src/service.json + optional joined service): only for people who are in the tree and not living.
    raw_service = list(read_json(os.path.join(SRC, "service.json"), {}).get("service", []))
    for entry, idmap in joined_specs:
        if entry.get("service"):
            for js in read_json(entry["service"], {}).get("service", []):
                sc = dict(js)
                if "person" in sc:
                    sc["person"] = _map_pid(sc["person"], idmap)
                raw_service.append(sc)
    pub_service, priv_service = [], []
    for s in raw_service:
        spid = str(s.get("person") or "").strip("@")
        s = dict(s, person=spid)
        if spid not in people:
            story_problems.append(f"service.json: no such person {spid}")
        elif spid in living:
            raise SystemExit(f"service.json: {spid} is living and may not appear")
        elif spid in recent:
            priv_service.append(dict(s, _priv_pids=[spid]))
        else:
            pub_service.append(s)

    # Street-level neighborhood tours (site-src/neighborhoods.json): only non-living people may appear.
    # Portraits & family photographs (site-src/portraits.json + optional joined portraits): follow living/recent privacy.
    p_doc = read_json(os.path.join(SRC, "portraits.json"), {})
    raw_portraits = dict(p_doc.get("portraits", {}))
    raw_photos = list(p_doc.get("photos", []))
    for entry, idmap in joined_specs:
        if entry.get("portraits"):
            jp_doc = read_json(entry["portraits"], {})
            for rpid, pinfo in jp_doc.get("portraits", {}).items():
                mapped_pid = idmap.get(rpid.strip("@"), rpid.strip("@"))
                raw_portraits.setdefault(mapped_pid, pinfo)
            for ph in jp_doc.get("photos", []):
                ph_copy = dict(ph)
                ph_copy["people"] = [idmap.get(str(x).strip("@"), str(x).strip("@")) for x in ph.get("people", [])]
                raw_photos.append(ph_copy)
    portrait_count = 0
    for rpid, pinfo in raw_portraits.items():
        pid = str(rpid).strip("@")
        if pid not in people:
            story_problems.append(f"portraits.json: no such person {pid}")
            continue
        if isinstance(pinfo, str):
            pinfo = {"file": pinfo}
        if not isinstance(pinfo, dict) or not pinfo.get("file"):
            continue
        fpath = resolve_source_path(pinfo["file"])
        if not fpath:
            story_problems.append(f"portraits.json: missing image {pinfo['file']} for {pid}")
            continue
        is_priv = pid in living or pid in recent
        cite_str = pinfo.get("cite") or pinfo.get("title") or f"Family photograph of {names.get(pid) or pid}"
        target_imgs = priv_imgs if is_priv else pub_imgs
        key = make_image(fpath, bool(is_priv), target_imgs, cite_str, pid)
        if not key:
            continue
        target_imgs[key]["group"] = "Family photographs"
        if pinfo.get("title"):
            t_str = str(pinfo["title"]).strip()
            if not is_priv and any(re.search(rf"\b{re.escape(lnm.lower())}\b", t_str.lower()) for lnm in living_only_names):
                raise SystemExit(f"portraits.json: living person named in public portrait title for {pid}")
            target_imgs[key]["title"] = t_str
        if pinfo.get("yr"):
            target_imgs[key]["yr"] = int(pinfo["yr"])
        p_obj = {"key": key}
        if pinfo.get("crop"):
            p_obj["pos"] = str(pinfo["crop"]).strip()
        if is_priv:
            pe = priv_people.setdefault(pid, {})
            pe["portrait"] = p_obj
            pe["img"] = sorted(set((pub_people.get(pid, {}).get("img") or []) + (pe.get("img") or []) + [key]))
        else:
            pub_people[pid]["portrait"] = p_obj
            pub_people[pid]["img"] = sorted(set((pub_people[pid].get("img") or []) + [key]))
        portrait_count += 1

    for ph in raw_photos:
        if not isinstance(ph, dict) or not ph.get("file"):
            continue
        pids = []
        for rpid in ph.get("people", []):
            pid = str(rpid).strip("@")
            if pid not in people:
                story_problems.append(f"portraits.json: no such person {pid}")
            else:
                pids.append(pid)
        if not pids:
            continue
        fpath = resolve_source_path(ph["file"])
        if not fpath:
            story_problems.append(f"portraits.json: missing image {ph['file']}")
            continue
        is_priv = any(pid in living or pid in recent for pid in pids)
        cite_str = ph.get("cite") or ph.get("title") or "Family photograph"
        target_imgs = priv_imgs if is_priv else pub_imgs
        key = make_image(fpath, bool(is_priv), target_imgs, cite_str, pids[0])
        if not key:
            continue
        for pid in pids[1:]:
            if pid not in target_imgs[key]["people"]:
                target_imgs[key]["people"].append(pid)
        target_imgs[key]["group"] = "Family photographs"
        if ph.get("title"):
            t_str = str(ph["title"]).strip()
            if not is_priv and any(re.search(rf"\b{re.escape(lnm.lower())}\b", t_str.lower()) for lnm in living_only_names):
                raise SystemExit("portraits.json: living person named in public family photograph title")
            target_imgs[key]["title"] = t_str
        if ph.get("yr"):
            target_imgs[key]["yr"] = int(ph["yr"])
        photo_aud = sorted({x for p in pids for x in ([p] if p in living else audience.get(p, []))}) if is_priv else []
        lv_in_photo = sorted(p for p in pids if p in living)
        if is_priv and lv_in_photo:
            image_required_living[key] = lv_in_photo
        for pid in pids:
            if is_priv:
                pe = priv_people.setdefault(pid, {})
                pe["img"] = sorted(set((pub_people.get(pid, {}).get("img") or []) + (pe.get("img") or []) + [key]))
                if pid not in living and photo_aud:
                    audience[pid] = sorted(set(audience.get(pid, [])) | set(photo_aud))
            else:
                pub_people[pid]["img"] = sorted(set((pub_people[pid].get("img") or []) + [key]))
        portrait_count += 1

    raw_neighborhoods = list(read_json(os.path.join(SRC, "neighborhoods.json"), {}).get("neighborhoods", []))
    nb_slugs = {nb.get("slug") for nb in raw_neighborhoods if nb.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("neighborhoods"):
            for jnb in read_json(entry["neighborhoods"], {}).get("neighborhoods", []):
                nbc = _dedup_slug(dict(jnb), nb_slugs)
                nbc["stops"] = [
                    dict(st, people=_map_pids(st.get("people"), idmap))
                    for st in jnb.get("stops", [])
                ]
                raw_neighborhoods.append(nbc)
    pub_neighborhoods, priv_neighborhoods = [], []
    for nb in raw_neighborhoods:
        nb_copy = dict(nb)
        pub_stops, priv_stops = [], []
        priv_nb_pids = set()
        for st in nb.get("stops", []):
            st_copy = dict(st)
            valid_pids = []
            for pid in st.get("people", []):
                pid = str(pid).strip("@")
                if pid not in people:
                    story_problems.append(f"neighborhoods.json: no such person {pid}")
                elif pid in living:
                    raise SystemExit(f"neighborhoods.json: {pid} is living and may not appear")
                else:
                    valid_pids.append(pid)
            st_copy["people"] = valid_pids
            if (st_copy.get("lat") is None or st_copy.get("lon") is None) and st_copy.get("place"):
                r = places_raw.get(st_copy["place"])
                if r and r.get("precision") == "place":
                    st_copy["lat"] = r["lat"]
                    st_copy["lon"] = r["lon"]
                    if "approx" not in st_copy:
                        st_copy["approx"] = bool(r.get("dropped")) or bool(r.get("approx"))
                else:
                    story_problems.append(f"neighborhoods.json: place not on the map: {st_copy['place']}")
            rc_in_stop = [p for p in valid_pids if p in recent]
            if rc_in_stop:
                priv_stops.append(st_copy)
                priv_nb_pids.update(rc_in_stop)
            else:
                pub_stops.append(st_copy)
        blob_low = json.dumps(dict(nb_copy, stops=pub_stops + priv_stops), ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"neighborhoods.json: {lnm} is living and may not appear")
        if pub_stops:
            pub_neighborhoods.append(dict(nb_copy, stops=pub_stops))
        if priv_stops:
            priv_neighborhoods.append(dict(nb_copy, stops=priv_stops, _priv_pids=sorted(priv_nb_pids)))

    # Immigrant crossings (site-src/voyages.json + optional joined voyages): only non-living people may appear.
    raw_voyages = list(read_json(os.path.join(SRC, "voyages.json"), {}).get("voyages", []))
    vy_slugs = {vy.get("slug") for vy in raw_voyages if vy.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("voyages"):
            for jvy in read_json(entry["voyages"], {}).get("voyages", []):
                vyc = _dedup_slug(dict(jvy), vy_slugs)
                vyc["people"] = _map_pids(jvy.get("people"), idmap)
                if isinstance(jvy.get("passengers"), dict):
                    vyc["passengers"] = {_map_pid(k, idmap): v for k, v in jvy["passengers"].items()}
                raw_voyages.append(vyc)
    voyages = []
    for vy in raw_voyages:
        vy_copy = dict(vy)
        valid_pids = []
        for pid in vy.get("people", []):
            pid = str(pid).strip("@")
            if pid not in people:
                story_problems.append(f"voyages.json: no such person {pid}")
            elif pid in living:
                raise SystemExit(f"voyages.json: {pid} is living and may not appear")
            else:
                valid_pids.append(pid)
        vy_copy["people"] = valid_pids
        if isinstance(vy.get("passengers"), dict):
            pax_out = {}
            for pid, note in vy["passengers"].items():
                pid = str(pid).strip("@")
                if pid in living:
                    raise SystemExit(f"voyages.json: {pid} is living and may not appear")
                if pid in people:
                    pax_out[pid] = note
                else:
                    story_problems.append(f"voyages.json: no such person {pid}")
            vy_copy["passengers"] = pax_out
        for slot in ("origin", "from", "to", "settle"):
            pl_key = vy_copy.get(f"{slot}_place")
            ll_key = f"{slot}_ll"
            if vy_copy.get(ll_key) is None and pl_key:
                r = places_raw.get(pl_key)
                if r and r.get("precision") == "place":
                    vy_copy[ll_key] = [r["lat"], r["lon"]]
                    if not vy_copy.get(slot):
                        vy_copy[slot] = short_place(r.get("label") or pl_key)
                else:
                    story_problems.append(f"voyages.json: place not on the map: {pl_key}")
        blob_low = json.dumps(vy_copy, ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"voyages.json: {lnm} is living and may not appear")
        voyages.append(vy_copy)

    # Ancestral village clusters & godparent/witness ties (site-src/villages.json): only non-living people may appear.
    def _clean_pid_list(raw_pids, label):
        out = []
        for pid in raw_pids or []:
            pid = str(pid).strip("@")
            if pid not in people:
                story_problems.append(f"{label}: no such person {pid}")
            elif pid in living:
                raise SystemExit(f"{label}: {pid} is living and may not appear")
            else:
                out.append(pid)
        return out

    raw_villages = list(read_json(os.path.join(SRC, "villages.json"), {}).get("villages", []))
    vl_slugs = {vl.get("slug") for vl in raw_villages if vl.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("villages"):
            for jvl in read_json(entry["villages"], {}).get("villages", []):
                vlc = _dedup_slug(dict(jvl), vl_slugs)
                vlc["places"] = [dict(p, people=_map_pids(p.get("people"), idmap)) for p in jvl.get("places", [])]
                vlc["ties"] = [dict(t, people=_map_pids(t.get("people"), idmap)) for t in jvl.get("ties", [])]
                if jvl.get("disambiguations"):
                    vlc["disambiguations"] = [
                        dict(d, people=_map_pids(d.get("people"), idmap)) for d in jvl.get("disambiguations", [])
                    ]
                raw_villages.append(vlc)
    villages = []
    for vl in raw_villages:
        vl_copy = dict(vl)
        places_out = []
        for pl_item in vl.get("places", []):
            pc = dict(pl_item)
            pc["people"] = _clean_pid_list(pl_item.get("people"), "villages.json")
            if (pc.get("lat") is None or pc.get("lon") is None) and pc.get("place"):
                r = places_raw.get(pc["place"])
                if r and r.get("precision") == "place":
                    pc["lat"] = r["lat"]
                    pc["lon"] = r["lon"]
                else:
                    story_problems.append(f"villages.json: place not on the map: {pc['place']}")
            places_out.append(pc)
        vl_copy["places"] = places_out
        ties_out = []
        for tie in vl.get("ties", []):
            tc = dict(tie)
            tc["people"] = _clean_pid_list(tie.get("people"), "villages.json")
            ties_out.append(tc)
        vl_copy["ties"] = ties_out
        dis_out = []
        for dis in vl.get("disambiguations", []):
            dc = dict(dis)
            dc["people"] = _clean_pid_list(dis.get("people"), "villages.json")
            dis_out.append(dc)
        if dis_out:
            vl_copy["disambiguations"] = dis_out
        blob_low = json.dumps(vl_copy, ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"villages.json: {lnm} is living and may not appear")
        villages.append(vl_copy)

    # Frontier land grants, survey plats & chains of title (site-src/plats.json + optional joined plats): only non-living people may appear.
    raw_plats = list(read_json(os.path.join(SRC, "plats.json"), {}).get("plats", []))
    pl_slugs = {pl.get("slug") for pl in raw_plats if pl.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("plats"):
            for jpl in read_json(entry["plats"], {}).get("plats", []):
                plc = _dedup_slug(dict(jpl), pl_slugs)
                plc["people"] = _map_pids(jpl.get("people"), idmap)
                if jpl.get("transfers"):
                    plc["transfers"] = [
                        dict(tr, people=_map_pids(tr.get("people"), idmap)) if "people" in tr else dict(tr)
                        for tr in jpl.get("transfers", [])
                    ]
                raw_plats.append(plc)
    plats = []
    for pl in raw_plats:
        pl_copy = dict(pl)
        pl_copy["people"] = _clean_pid_list(pl.get("people"), "plats.json")
        if (pl_copy.get("lat") is None or pl_copy.get("lon") is None) and pl_copy.get("place"):
            r = places_raw.get(pl_copy["place"])
            if r and r.get("precision") == "place":
                pl_copy["lat"] = r["lat"]
                pl_copy["lon"] = r["lon"]
            else:
                story_problems.append(f"plats.json: place not on the map: {pl_copy['place']}")
        trs_out = []
        for tr in pl.get("transfers", []):
            tc = dict(tr)
            if "people" in tr:
                tc["people"] = _clean_pid_list(tr.get("people"), "plats.json")
            trs_out.append(tc)
        if trs_out:
            pl_copy["transfers"] = trs_out
        blob_low = json.dumps(pl_copy, ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"plats.json: {lnm} is living and may not appear")
        plats.append(pl_copy)

    def _register_curated_image(fname, cite_str, pid_list):
        if not fname:
            return fname, None
        base_fn = os.path.basename(str(fname).strip())
        if not cite_str or not allowed(cite_str):
            return base_fn, None
        fpath = resolve_source_path(str(fname).strip()) or resolve_source_path(os.path.join("sources", base_fn))
        if not fpath:
            return base_fn, None
        is_priv = (
            any(p in living or p in recent for p in (pid_list or []))
            or (fpath in priv_image_paths)
            or bool(MODERN_CENSUS_RE.search(cite_str + " " + base_fn))
        )
        target_imgs = priv_imgs if is_priv else pub_imgs
        lead_pid = (pid_list or [""])[0]
        key = make_image(fpath, bool(is_priv), target_imgs, cite_str, lead_pid)
        if key:
            for pid in (pid_list or [])[1:]:
                if pid and pid not in target_imgs[key]["people"]:
                    target_imgs[key]["people"].append(pid)
            for pid in (pid_list or []):
                if not pid:
                    continue
                if is_priv:
                    pe = priv_people.setdefault(pid, {})
                    pe["img"] = sorted(set((pub_people.get(pid, {}).get("img") or []) + (pe.get("img") or []) + [key]))
                elif pid in pub_people:
                    pub_people[pid]["img"] = sorted(set((pub_people[pid].get("img") or []) + [key]))
        return os.path.basename(fpath), (key if is_priv else None)

    # Short 1-minute archival scene cards (site-src/curiosities.json + optional joined curiosities): only non-living people may appear.
    raw_curiosities = list(read_json(os.path.join(SRC, "curiosities.json"), {}).get("curiosities", []))
    cu_slugs = {cu.get("slug") for cu in raw_curiosities if cu.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("curiosities"):
            for jcu in read_json(entry["curiosities"], {}).get("curiosities", []):
                cuc = _dedup_slug(dict(jcu), cu_slugs)
                cuc["people"] = _map_pids(jcu.get("people"), idmap)
                raw_curiosities.append(cuc)
    pub_curiosities, priv_curiosities = [], []
    for cu in raw_curiosities:
        cu_copy = dict(cu)
        cu_copy["people"] = _clean_pid_list(cu.get("people"), "curiosities.json")
        priv_keys = []
        if cu_copy.get("files"):
            cu_cite = cu_copy.get("src") or cu_copy.get("title") or ""
            reg_files = []
            for fn in cu_copy["files"]:
                bfn, pk = _register_curated_image(fn, cu_cite, cu_copy["people"])
                reg_files.append(bfn)
                if pk:
                    priv_keys.append(pk)
            cu_copy["files"] = reg_files
        if (cu_copy.get("lat") is None or cu_copy.get("lon") is None) and cu_copy.get("place"):
            r = places_raw.get(cu_copy["place"])
            if r and r.get("precision") == "place":
                cu_copy["lat"] = r["lat"]
                cu_copy["lon"] = r["lon"]
            else:
                story_problems.append(f"curiosities.json: place not on the map: {cu_copy['place']}")
        blob_low = json.dumps(cu_copy, ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"curiosities.json: {lnm} is living and may not appear")
        rc_pids = [p for p in cu_copy["people"] if p in recent]
        if rc_pids:
            priv_curiosities.append(dict(cu_copy, _priv_pids=rc_pids, _img_keys=priv_keys))
        else:
            pub_curiosities.append(cu_copy)

    # Signatures, house marks, monograms & seals gallery (site-src/signatures.json + optional joined signatures): only non-living people may appear.
    raw_signatures = list(read_json(os.path.join(SRC, "signatures.json"), {}).get("signatures", []))
    sg_slugs = {sg.get("slug") for sg in raw_signatures if sg.get("slug")}
    for entry, idmap in joined_specs:
        if entry.get("signatures"):
            for jsg in read_json(entry["signatures"], {}).get("signatures", []):
                sgc = _dedup_slug(dict(jsg), sg_slugs)
                sgc["people"] = _map_pids(jsg.get("people"), idmap)
                raw_signatures.append(sgc)
    pub_signatures, priv_signatures = [], []
    for sg in raw_signatures:
        sg_copy = dict(sg)
        sg_copy["people"] = _clean_pid_list(sg.get("people"), "signatures.json")
        priv_keys = []
        if sg_copy.get("file"):
            bfn, pk = _register_curated_image(
                sg_copy["file"], sg_copy.get("src") or sg_copy.get("title") or "", sg_copy["people"]
            )
            sg_copy["file"] = bfn
            if pk:
                priv_keys.append(pk)
        blob_low = json.dumps(sg_copy, ensure_ascii=False).lower()
        for lnm in living_only_names:
            if re.search(rf"\b{re.escape(lnm.lower())}\b", blob_low):
                raise SystemExit(f"signatures.json: {lnm} is living and may not appear")
        rc_pids = [p for p in sg_copy["people"] if p in recent]
        if rc_pids:
            priv_signatures.append(dict(sg_copy, _priv_pids=rc_pids, _img_keys=priv_keys))
        else:
            pub_signatures.append(sg_copy)

    pub_chapters, priv_chapters = [], []
    for ch in chapters:
        ch_blob = json.dumps(ch, ensure_ascii=False)
        lids = _living_ids_in_text(ch_blob, ignore_attribution=True)
        if lids:
            bad_nm = next((names.get(x) or x for x in sorted(lids)), "living person")
            raise SystemExit(f"stories/{ch['slug']}: {bad_nm} is living and may not appear")
        ch_pids = set(ch.get("people") or []) | {st.get("person") for st in ch.get("steps") or [] if st.get("person")}
        rc_pids = sorted(p for p in ch_pids if p in recent)
        if rc_pids:
            priv_chapters.append(dict(ch, _priv_pids=rc_pids))
        else:
            pub_chapters.append(ch)

    lens_count = enrich_magic_lens(pub_imgs, living_only_names, names_map=names, living_set=living)

    # Purge any stale or moved WebP files from site/img/ and private/img/ so private scans never linger publicly.
    for folder, active_keys in ((os.path.join(SITE, "img"), pub_imgs), (os.path.join(PRIV, "img"), priv_imgs)):
        if os.path.isdir(folder):
            keep_files = {f"{k}.webp" for k in active_keys} | {f"{k}_t.webp" for k in active_keys}
            for fn in os.listdir(folder):
                if fn.endswith(".webp") and fn not in keep_files:
                    os.remove(os.path.join(folder, fn))

    joined_meta = [
        {
            "offset": entry.get("offset", 1000000 * (idx + 1)),
            "label": entry.get("label", ""),
            "same": [v.strip("@") for v in (entry.get("same_people") or {}).values()],
        }
        for idx, entry in enumerate(SITE_CONF["joined_trees"] or [])
    ]
    site = {k: SITE_CONF[k] for k in ("name", "owner_name", "root_name", "story_footer", "history_footer", "origins_note",
                                      "request_example", "regions", "countries")}
    public = {"built": date.today().isoformat(), "schema": 2, "root": root, "site": site, "joined": joined_meta, "people": pub_people, "fams": pub_fams,
              "places": places, "images": pub_imgs, "history": history, "lines": lines, "stories": pub_chapters, "service": pub_service,
              "neighborhoods": pub_neighborhoods, "voyages": voyages, "villages": villages, "plats": plats,
              "curiosities": pub_curiosities, "signatures": pub_signatures}
    private = {"built": public["built"], "schema": 2, "people": priv_people, "fams": priv_fams, "images": priv_imgs,
               "graph": graph, "living": sorted(living),
               "audience": {k: audience[k] for k in set(priv_people) | recent if k not in living and audience.get(k)},
               "names": {k: names[k] for k in living}}
    if required_living:
        private["required_living"] = required_living
    if image_required_living:
        private["image_required_living"] = image_required_living
    if priv_chapters:
        private["stories"] = priv_chapters
    if priv_service:
        private["service"] = priv_service
    if priv_neighborhoods:
        private["neighborhoods"] = priv_neighborhoods
    if priv_curiosities:
        private["curiosities"] = priv_curiosities
    if priv_signatures:
        private["signatures"] = priv_signatures

    data_dir = os.path.join(SITE, "data")
    os.makedirs(data_dir, exist_ok=True)
    for old_fn in os.listdir(data_dir):
        if re.match(r"^(?:boot|archive)\.v[0-9a-f]+\.json(?:\.gz)?$", old_fn):
            os.remove(os.path.join(data_dir, old_fn))

    # Build lightweight ~170 KB gzipped boot payload + lazy archive payload for fast mobile startup.
    boot_people = {}
    archive_people = {}
    for k, rec in pub_people.items():
        if rec.get("lv"):
            boot_people[k] = rec
            continue
        evs = rec.get("ev") or []
        b_ev = next((e for e in evs if e.get("t") in ("Born", "Christened", "Baptized") and e.get("pk")), None)
        d_ev = next((e for e in evs if e.get("t") in ("Died", "Buried") and e.get("pk")), None)
        lite = {fk: fv for fk, fv in rec.items() if fk not in ("ev", "notes", "story")}
        if b_ev:
            lite["bpk"] = b_ev["pk"]
        if d_ev:
            lite["dpk"] = d_ev["pk"]
        if rec.get("story"):
            lite["hasStory"] = 1
        boot_people[k] = lite
        if evs or rec.get("notes") or rec.get("story"):
            archive_people[k] = {"ev": evs, "notes": rec.get("notes") or [], "story": rec.get("story") or []}

    boot_fams = {f: {"h": v["h"], "w": v["w"], "c": v["c"]} for f, v in pub_fams.items()}
    archive_fams = {f: v["ev"] for f, v in pub_fams.items() if v.get("ev")}
    boot_imgs = {
        k: {fk: v[fk] for fk in ("src", "th", "w", "h", "title", "group", "yr", "people") if fk in v}
        for k, v in pub_imgs.items()
    }
    archive_imgs = {
        k: {fk: v[fk] for fk in ("file", "cite", "tr", "lens", "crop_key", "page_key") if fk in v}
        for k, v in pub_imgs.items()
    }
    boot_stories = [
        {"slug": c["slug"], "title": c["title"], "subtitle": c["subtitle"], "line": c["line"], "people": c["people"],
         "stepCount": len(c.get("steps") or [])}
        for c in pub_chapters
    ]
    boot_data = {
        "built": public["built"], "schema": 2, "partial": 1, "root": root, "site": site, "joined": joined_meta,
        "people": boot_people, "fams": boot_fams, "places": places, "images": boot_imgs,
        "history": history, "lines": lines, "stories": boot_stories,
        "service": [], "neighborhoods": [], "voyages": [], "villages": [], "plats": [], "curiosities": [], "signatures": [],
        "counts": {
            "stories": len(pub_chapters), "service": len(pub_service), "neighborhoods": len(pub_neighborhoods),
            "voyages": len(voyages), "villages": len(villages), "plats": len(plats),
            "curiosities": len(pub_curiosities), "signatures": len(pub_signatures),
        },
    }
    archive_data = {
        "schema": 2, "people": archive_people, "fams": archive_fams, "images": archive_imgs,
        "stories": pub_chapters, "service": pub_service, "neighborhoods": pub_neighborhoods,
        "voyages": voyages, "villages": villages, "plats": plats,
        "curiosities": pub_curiosities, "signatures": pub_signatures,
    }

    _write_json_with_gz(os.path.join(data_dir, "public.json"), public)
    with open(os.path.join(PRIV, "private.json"), "w", encoding="utf-8") as f:
        json.dump(private, f, ensure_ascii=False, separators=(",", ":"))
    tmp_boot = os.path.join(data_dir, "boot.tmp.json")
    tmp_arch = os.path.join(data_dir, "archive.tmp.json")
    b_hash = _write_json_with_gz(tmp_boot, boot_data)
    a_hash = _write_json_with_gz(tmp_arch, archive_data)
    boot_rel = f"data/boot.v{b_hash}.json"
    arch_rel = f"data/archive.v{a_hash}.json"
    os.replace(tmp_boot, os.path.join(SITE, boot_rel))
    os.replace(tmp_boot + ".gz", os.path.join(SITE, boot_rel + ".gz"))
    os.replace(tmp_arch, os.path.join(SITE, arch_rel))
    os.replace(tmp_arch + ".gz", os.path.join(SITE, arch_rel + ".gz"))

    # Version stamps on the script, stylesheet, and vendored Leaflet links, plus split-bundle URLs on <html>.
    with open(os.path.join(SRC, "index.html"), encoding="utf-8") as f:
        page = f.read().replace("{{SITE_NAME}}", html.escape(SITE_CONF["name"]))
    page = page.replace('<html lang="en">', f'<html lang="en" data-boot="{boot_rel}" data-archive="{arch_rel}">', 1)
    for f in ("app.js", "style.css"):
        shutil.copy(os.path.join(SRC, f), os.path.join(SITE, f))
        with open(os.path.join(SRC, f), "rb") as fh:
            stamp = hashlib.sha1(fh.read()).hexdigest()[:10]
        page = page.replace(f'"{f}"', f'"{f}?v={stamp}"')
    v_src = os.path.join(SRC, "vendor")
    if os.path.isdir(v_src):
        v_dst = os.path.join(SITE, "vendor")
        os.makedirs(v_dst, exist_ok=True)
        for vf in os.listdir(v_src):
            sp = os.path.join(v_src, vf)
            if os.path.isfile(sp):
                shutil.copy2(sp, os.path.join(v_dst, vf))
                with open(sp, "rb") as fh:
                    vstamp = hashlib.sha1(fh.read()).hexdigest()[:10]
                page = page.replace(f'"vendor/{vf}"', f'"vendor/{vf}?v={vstamp}"')
    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)

    total_service = len(pub_service) + len(priv_service)
    total_nb = len({nb.get("slug") for nb in pub_neighborhoods + priv_neighborhoods})
    total_cu = len(pub_curiosities) + len(priv_curiosities)
    total_sg = len(pub_signatures) + len(priv_signatures)
    total_ch = len(pub_chapters) + len(priv_chapters)
    unplaced = sorted(pl for pl in used_places if pl not in places)
    print(f"site/: {len(pub_people)} people ({len(living)} living as stubs, {len(recent)} recent), "
          f"{len(pub_imgs)} public images, {len(places)} mapped places, {len(lines)} lines, {len(history)} historical events")
    print(f"private/: {len(priv_people)} records, {len(priv_imgs)} private images")
    if _SKIPPED_ARCHIVE:
        print(f"archive: {len(_SKIPPED_ARCHIVE)} manifest images skipped (not on local disk and S3 unavailable)")
    print(f"{total_service} service records")
    if total_nb:
        print(f"{total_nb} neighborhood tours")
    if voyages:
        print(f"{len(voyages)} immigrant voyages")
    if villages:
        print(f"{len(villages)} ancestral village clusters")
    if plats:
        print(f"{len(plats)} land plats")
    if total_cu:
        print(f"{total_cu} curiosity scenes")
    if total_sg:
        print(f"{total_sg} signatures and marks")
    if portrait_count:
        print(f"{portrait_count} family portraits")
    if lens_count:
        print(f"{lens_count} deciphered manuscripts")
    print(f"{total_ch} story chapters" + (": " + "; ".join(story_problems) if story_problems else ""))
    print(f"stories matched to {len(stories)} people; {len(unmatched)} headings unmatched; {len(unplaced)} places not mapped")
    if persp_left:
        print(f"\n{len(persp_left)} phrases name the project's root person and are shown to every reader as written "
              "(reword them, for example as a relationship the build can tie to one person):\n  " + "\n  ".join(persp_left))
    if REPORT:
        print("\nUnmatched story headings:\n  " + "\n  ".join(unmatched))
        print("\nPlaces not on the map:\n  " + "\n  ".join(unplaced))


if __name__ == "__main__":
    main()
