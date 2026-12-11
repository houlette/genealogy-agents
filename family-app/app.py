"""Sign-in app for the family website (site-src/README.md and family-app/DEPLOYING.md).

Caddy asks GET /auth/check before serving any file of the static site; this app
answers from its session table. The app also runs the email sign-in, the access
requests the admin approves or denies, the admin page, and the per-reader data:
/api/me, /api/private (living relatives under the grandparents rule) and
/pimg/<file> (private images).

Settings come from the environment (see DEPLOYING.md). The site's name, the
admin's name and the root person default to what tools/build_site.py wrote
into public.json from site-src/site.json and project.json. Claude, 9 November
2026; made project-neutral for genealogy-agents, 17 November 2026.
"""
import hashlib
import html
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from typing import Optional
from urllib.parse import quote, urlparse

from fastapi import BackgroundTasks, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

try:
    from starlette.concurrency import run_in_threadpool
except ImportError:  # pragma: no cover - fallback for pure unit-test stubs
    async def run_in_threadpool(fn, *args, **kwargs):
        return fn(*args, **kwargs)

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()
DATA_DIR = os.environ.get("DATA_DIR", "./data")
PRIVATE_DIR = os.environ.get("PRIVATE_DIR", "../private")
SITE_DIR = os.environ.get("SITE_DIR", "")  # set only for local testing without Caddy
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "console")
MAIL_FROM = os.environ.get("MAIL_FROM", "Family History <family@example.com>")
REPLY_TO = os.environ.get("REPLY_TO", ADMIN_EMAIL)
SES_REGION = os.environ.get("SES_REGION", "us-east-1")
# EMAIL_BACKEND=smtp: any mail server or sending service with SMTP over TLS, for example Resend
# (smtp.resend.com, port 587 with STARTTLS, user "resend", password the API key). Port 465 uses TLS from the
# start; some hosts, Hetzner among them, block it.
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SECURE = BASE_URL.startswith("https://")

LEGACY_COOKIE = "fh_session"
COOKIE = "__Host-fh_session" if SECURE else LEGACY_COOKIE
SESSION_DAYS = 365
LINK_MINUTES = 60
WELCOME_LINK_DAYS = 14
REVIEW_MAX_DAYS = 14
LINK_MAX_USES = 5
CODE_MAX_FAILS = 5
MIN_PASSWORD_LEN = 6
MAX_PASSWORD_LEN = 256
PBKDF2_ITERS = 600_000
LEGACY_PBKDF2_ITERS = 240_000
SEEN_THROTTLE_SECONDS = 300

DEFAULT_REQUEST_EXAMPLE = "for example, \"Aunt Carol's daughter\""
_data_lock = threading.Lock()


def public_path():
    return os.environ.get("PUBLIC_JSON") or os.path.join(SITE_DIR or os.path.join(PRIVATE_DIR, "..", "site"), "data", "public.json")


_public = {"mtime": None, "data": {}}


def public_data():
    """public.json from the build, reread thread-safely when it changes; empty if it is missing."""
    path = public_path()
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _public["mtime"] != mtime:
        with _data_lock:
            if _public["mtime"] != mtime:
                try:
                    with open(path, encoding="utf-8") as f:
                        _public.update(mtime=mtime, data=json.load(f))
                except (OSError, ValueError):
                    return _public["data"] or {}
    return _public["data"]


def site_setting(key, default):
    return (public_data().get("site") or {}).get(key) or default


def site_name():
    return os.environ.get("SITE_NAME") or site_setting("name", "Our Family History")


def owner_name():
    """The admin, as relatives know them: "Your request has gone to <owner>"."""
    return os.environ.get("OWNER_NAME") or site_setting("owner_name", "the family historian")


def request_example():
    return site_setting("request_example", DEFAULT_REQUEST_EXAMPLE)


def admin_person():
    return os.environ.get("ADMIN_PERSON") or public_data().get("root") or "I1"


log = logging.getLogger("family")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

if SITE_DIR:
    try:
        from fastapi.middleware.gzip import GZipMiddleware
        app.add_middleware(GZipMiddleware, minimum_size=1000)
    except Exception:
        pass


# ---------- storage ----------

def db():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(os.path.join(DATA_DIR, "family.db"), timeout=10.0)
    con.row_factory = sqlite3.Row
    con.execute("pragma busy_timeout = 10000")
    return con


SCHEMA = """
create table if not exists readers (email text primary key, name text, person text, status text not null,
  note text, created real, decided real, pw_hash text);
create table if not exists requests (id integer primary key, email text not null, name text, relation text,
  message text, created real, status text not null default 'pending', review_hash text);
create table if not exists links (hash text primary key, email text not null, expires real not null, used real,
  code_hash text, uses integer not null default 0, failed_uses integer not null default 0);
create table if not exists sessions (hash text primary key, email text not null, created real, expires real, seen real);
create table if not exists hits (key text not null, at real not null);
create table if not exists contributions (id integer primary key, email text not null, name text, person text, message text,
  file text, file_type text, created real, status text not null default 'new',
  prompt text, audio text, audio_type text, shared integer not null default 0);
create index if not exists idx_hits_key_at on hits(key, at);
create index if not exists idx_links_email on links(email);
create index if not exists idx_sessions_email on sessions(email);
"""


def _ensure_columns(con, table, cols):
    existing = {c[1] for c in con.execute(f"pragma table_info({table})")}
    for col_name, col_def in cols:
        if col_name not in existing:
            con.execute(f"alter table {table} add column {col_name} {col_def}")


@app.on_event("startup")
def startup():
    now = time.time()
    with closing(db()) as con:
        con.execute("pragma journal_mode = WAL")
        con.execute("pragma synchronous = NORMAL")
        con.executescript(SCHEMA)
        _ensure_columns(con, "requests", [("birth_name", "text")])
        _ensure_columns(con, "readers", [("pw_hash", "text")])
        _ensure_columns(con, "links", [
            ("code_hash", "text"),
            ("uses", "integer not null default 0"),
            ("failed_uses", "integer not null default 0"),
        ])
        _ensure_columns(con, "contributions", [
            ("prompt", "text"),
            ("audio", "text"),
            ("audio_type", "text"),
            ("shared", "integer not null default 0"),
        ])
        con.execute("delete from sessions where expires < ?", (now,))
        con.execute("delete from links where expires < ?", (now - 86400,))
        if ADMIN_EMAIL:
            con.execute("insert into readers(email, name, person, status, created, decided) values(?, ?, ?, 'approved', ?, ?) "
                        "on conflict(email) do update set status='approved'", (ADMIN_EMAIL, owner_name(), admin_person(), now, now))
        con.commit()


def h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password, stored):
    if not password or len(password) > MAX_PASSWORD_LEN or not stored or not stored.startswith("pbkdf2_sha256$"):
        return False
    parts = stored.split("$")
    try:
        if len(parts) == 4:
            iters = int(parts[1])
            salt = bytes.fromhex(parts[2])
            expected = bytes.fromhex(parts[3])
        elif len(parts) == 3:
            iters = LEGACY_PBKDF2_ITERS
            salt = bytes.fromhex(parts[1])
            expected = bytes.fromhex(parts[2])
        else:
            return False
    except ValueError:
        return False
    if iters < 50_000 or iters > 5_000_000:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return secrets.compare_digest(dk, expected)


def norm(email):
    return (email or "").strip().lower()


def valid_email(email):
    return 3 < len(email) < 255 and "@" in email and "." in email.split("@")[-1] and not any(c in email for c in " <>,;\"'\r\n")


def limited(key, n, seconds):
    """True if `key` has been hit n times in the last `seconds`; records a hit otherwise."""
    now = time.time()
    with closing(db()) as con:
        con.execute("delete from hits where at < ?", (now - 86400,))
        count = con.execute("select count(*) from hits where key = ? and at > ?", (key, now - seconds)).fetchone()[0]
        if count >= n:
            con.commit()
            return True
        con.execute("insert into hits values(?, ?)", (key, now))
        con.commit()
    return False


def _session_token(request):
    return request.cookies.get(COOKIE) or request.cookies.get(LEGACY_COOKIE)


def reader_for(request):
    tok = _session_token(request)
    if not tok:
        return None
    now = time.time()
    th = h(tok)
    with closing(db()) as con:
        row = con.execute("select r.*, s.seen as session_seen from sessions s join readers r on r.email = s.email "
                          "where s.hash = ? and s.expires > ? and r.status = 'approved'", (th, now)).fetchone()
        if row and now - (row["session_seen"] or 0) > SEEN_THROTTLE_SECONDS:
            con.execute("update sessions set seen = ? where hash = ?", (now, th))
            con.commit()
    if not row:
        return None
    out = dict(row)
    out.pop("session_seen", None)
    return out


def same_origin(request):
    """Reject cross-site form posts. Browsers send Origin on POST; fall back to Referer."""
    src = request.headers.get("origin") or request.headers.get("referer") or ""
    p_src, p_base = urlparse(src), urlparse(BASE_URL)
    return bool(p_base.scheme and p_base.netloc) and (p_src.scheme, p_src.netloc) == (p_base.scheme, p_base.netloc)


def client_ip(request):
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real
    xff = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if xff:
        return xff[-1]
    return request.client.host if request.client else "?"


MAX_FORM_BODY = 128 * 1024
MAX_CONTRIB_BODY = 35 * 1024 * 1024

if hasattr(app, "middleware"):
    @app.middleware("http")
    async def guard_request_bodies(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            path = request.url.path
            cap = MAX_CONTRIB_BODY if path == "/api/contribute" else MAX_FORM_BODY
            cl = request.headers.get("content-length")
            if cl:
                try:
                    if int(cl) > cap:
                        msg = "That upload is over the size limit; please send a smaller file." if path == "/api/contribute" else "Request too large."
                        return Response(msg, 413)
                except ValueError:
                    return Response("Bad Content-Length", 400)
            # Pre-check auth and origin on /api/contribute before Starlette spools multipart uploads to /tmp.
            if path == "/api/contribute":
                r = await run_in_threadpool(reader_for, request)
                if not r:
                    return Response("Please sign in again.", 401)
                if not same_origin(request):
                    return Response("Bad origin", 403)
        return await call_next(request)


# ---------- email ----------

def _mask_email(addr):
    if not addr or "@" not in addr:
        return "?"
    local, dom = addr.split("@", 1)
    return f"{local[:1]}***@{dom}"


def _safe_log_subject(subject):
    s = re.sub(r":\s*\d{6}\b", ": [redacted-code]", subject or "")
    s = re.sub(r"wrote about .*$", "wrote about a relative", s)
    s = re.sub(r": .+ asks to join$", ": access request", s)
    return s


def send_email(to, subject, text):
    """Send one email; return True if it went, False if the backend refused it.

    A refusal (for example SES in its sandbox, which sends only to verified
    addresses) is logged, not raised, so the database change that came before
    it still gets an answer page instead of "Internal server error".
    """
    try:
        if EMAIL_BACKEND == "ses":
            import boto3
            boto3.client("sesv2", region_name=SES_REGION).send_email(
                FromEmailAddress=MAIL_FROM, Destination={"ToAddresses": [to]},
                ReplyToAddresses=[REPLY_TO] if REPLY_TO else [],
                Content={"Simple": {"Subject": {"Data": subject}, "Body": {"Text": {"Data": text}}}})
            log.info("email sent to %s: %s", _mask_email(to), _safe_log_subject(subject))
        elif EMAIL_BACKEND == "smtp":
            import smtplib
            import ssl
            from email.message import EmailMessage
            from email.utils import formatdate, make_msgid
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = MAIL_FROM, to, subject
            m["Date"], m["Message-ID"] = formatdate(localtime=False), make_msgid(domain=MAIL_FROM.rsplit("@", 1)[-1].strip("> "))
            if REPLY_TO:
                m["Reply-To"] = REPLY_TO
            m.set_content(text)
            ctx = ssl.create_default_context()
            if SMTP_PORT == 465:
                server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=10)
            else:
                server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10)
                server.starttls(context=ctx)
            with server:
                if SMTP_USER:
                    server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(m)
            log.info("email sent to %s: %s", _mask_email(to), _safe_log_subject(subject))
        else:
            log.info("EMAIL (console backend)\nTo: %s\nSubject: %s\n\n%s\n", to, subject, text)
        return True
    except Exception:
        log.exception("email to %s failed: %s", _mask_email(to), _safe_log_subject(subject))
        return False


SAFE_HASH = re.compile(r"^#/[\w/%.~-]*$")
SAFE_NEXT_PATH = re.compile(r"^/(?:admin|review/[\w-]+)$")


def _clean_next(val):
    v = (val or "").strip()
    if SAFE_HASH.match(v) or SAFE_NEXT_PATH.match(v):
        return v
    return ""


def new_link_and_code(email, minutes, next_hash=""):
    tok = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(900000) + 100000}"
    em = norm(email)
    code_h = h(f"{em}:{code}")
    now = time.time()
    nt = _clean_next(next_hash)
    with closing(db()) as con:
        # Expire prior short-lived sign-in codes for this email so concurrent codes cannot stack.
        if minutes <= LINK_MINUTES:
            con.execute("update links set code_hash = null where email = ? and expires > ? and expires <= ?",
                        (em, now, now + LINK_MINUTES * 60 + 60))
        con.execute("insert into links(hash, email, expires, used, code_hash, uses, failed_uses) values(?, ?, ?, null, ?, 0, 0)",
                    (h(tok), em, now + minutes * 60, code_h))
        con.commit()
    tail = f"&next={quote(nt)}" if nt else ""
    return f"{BASE_URL}/auth/login?t={tok}{tail}", code


def new_link(email, minutes, next_hash=""):
    url, _ = new_link_and_code(email, minutes, next_hash)
    return url


def _start_session_response(email, next_target=""):
    nt = _clean_next(next_target)
    dest = nt if nt.startswith("/") else ("/" + nt)
    now = time.time()
    tok = secrets.token_urlsafe(32)
    with closing(db()) as con:
        con.execute("insert into sessions values(?, ?, ?, ?, ?)", (h(tok), email, now, now + SESSION_DAYS * 86400, now))
        con.commit()
    resp = RedirectResponse(dest, 303)
    resp.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, path="/", httponly=True, secure=SECURE, samesite="lax")
    return resp


# ---------- pages ----------

PREFS_BOOT = """<script>try{var p=JSON.parse(localStorage.getItem("fh_prefs")||"{}");if(p.theme==="light"||p.theme==="dark")document.documentElement.setAttribute("data-theme",p.theme);if(p.size==="large"||p.size==="xlarge")document.documentElement.setAttribute("data-size",p.size)}catch(e){}</script>"""

PW_TOGGLE_JS = """<script>document.addEventListener("click",function(e){var b=e.target.closest("[data-pwtog]");if(!b)return;var i=document.getElementById(b.getAttribute("data-pwtog"));if(!i)return;var show=i.type==="password";i.type=show?"text":"password";b.textContent=show?"Hide":"Show";b.setAttribute("aria-pressed",show?"true":"false")});</script>"""

STYLE = """<style>
:root{--bg:#f6f2ea;--surface:#fffdf8;--ink:#2b2620;--muted:#635a4e;--line:#ddd4c4;--ctrl:#8a7f70;--accent:#a64b26;--accent-ink:#fffdf8;font-size:106.25%}
:root[data-size="large"]{font-size:125%}
:root[data-size="xlarge"]{font-size:137.5%}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#1b1916;--surface:#24211d;--ink:#ece5d8;--muted:#b2a898;--line:#3a352e;--ctrl:#7f7668;--accent:#e08b63;--accent-ink:#1b1916}}
:root[data-theme="dark"]{--bg:#1b1916;--surface:#24211d;--ink:#ece5d8;--muted:#b2a898;--line:#3a352e;--ctrl:#7f7668;--accent:#e08b63;--accent-ink:#1b1916}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.55 "Source Sans 3",system-ui,sans-serif}
main{max-width:560px;margin:8vh auto;padding:0 16px}.box{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:28px}
h1{font:600 1.7rem/1.2 Fraunces,Georgia,serif;margin:0 0 12px}p{margin:0 0 14px}.muted{color:var(--muted);font-size:.92rem}
label{display:block;font-weight:600;margin:14px 0 4px}input,select,textarea{width:100%;font:inherit;padding:10px 12px;min-height:44px;border:1px solid var(--ctrl);border-radius:8px;background:var(--bg);color:var(--ink)}
.pwrow{display:flex;gap:8px;align-items:center}.pwrow input{flex:1;min-width:0}
.pwtog{margin-top:0;padding:8px 14px;min-height:44px;font-size:.92rem;border-radius:8px;background:transparent;color:var(--ink);border:1px solid var(--ctrl);cursor:pointer}
button,.btn{display:inline-block;margin-top:18px;font:600 1rem inherit;font-family:inherit;color:var(--accent-ink);background:var(--accent);border:0;border-radius:999px;padding:11px 22px;min-height:44px;cursor:pointer;text-decoration:none}
button.ghost,.btn.ghost{background:transparent;color:var(--ink);border:1px solid var(--ctrl)}.hp{position:absolute;left:-5000px}
.alert{padding:11px 14px;border-radius:8px;background:rgba(166,75,38,.12);background:color-mix(in srgb,var(--accent) 12%,var(--bg));border:1px solid var(--accent);margin:0 0 14px;font-size:.95rem}
.sep{margin:22px 0 16px;padding-top:16px;border-top:1px solid var(--line)}
.codein{letter-spacing:.22em;font-weight:600;font-size:1.3rem;text-align:center;max-width:220px}
.tablewrap{overflow-x:auto;max-width:100%}
table{width:100%;border-collapse:collapse;font-size:.92rem}td,th{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
.wide{max-width:980px}a{color:var(--accent)}form.inline{display:inline}form.inline button{margin-top:0;padding:8px 14px;min-height:40px;font-size:.88rem}
</style>"""


def _pw_input(input_id, name="password", autocomplete="current-password"):
    return (f'<div class="pwrow"><input id="{E(input_id)}" name="{E(name)}" type="password" '
            f'maxlength="{MAX_PASSWORD_LEN}" autocomplete="{E(autocomplete)}">'
            f'<button type="button" class="pwtog" data-pwtog="{E(input_id)}" aria-pressed="false" '
            f'aria-label="Show password">Show</button></div>')


def page(title, body, wide=False, headers=None):
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>{html.escape(title)}</title>
{PREFS_BOOT}<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600&family=Source+Sans+3:wght@400;600&display=swap" rel="stylesheet">{STYLE}</head>
<body><main class="{'wide' if wide else ''}"><div class="box">{body}</div></main>{PW_TOGGLE_JS}</body></html>""", headers=headers)


E = html.escape


# The part of an address after "#" (which person or chapter) never reaches the server on GET, so the sign-in page
# saves it in localStorage and also puts it in the form so the emailed sign-in link carries it across browsers.
REMEMBER_PAGE = """<script>try{if(location.hash.length>2){localStorage.setItem("family_next",JSON.stringify({h:location.hash,t:Date.now()}));var nh=document.getElementById("nhash");if(nh&&!nh.value)nh.value=location.hash}}catch(e){}</script>"""


@app.get("/healthz")
def healthz():
    with closing(db()) as con:
        con.execute("select 1").fetchone()
    _ = public_data()
    _ = private_data()
    return {"ok": True}


@app.get("/signin")
def signin_form(email: str = "", next: str = "/", hash: str = "", err: str = ""):
    nt = _clean_next(hash) or _clean_next(next)
    alert = f'<div class="alert" role="alert">{E(err)}</div>' if err else ""
    return page(f"Sign in: {site_name()}", f"""<h1>{E(site_name())}</h1>
<p>This is a private family history. Sign in with your email and password, or leave the password blank on your first visit to get a 6-digit code by email.</p>
{alert}<form method="post" action="/signin"><label for="e">Email address</label>
<input id="e" name="email" type="email" required autocomplete="username" value="{E(email)}">
<label for="pw">Password <span class="muted">(leave blank if you have not saved one yet)</span></label>
{_pw_input("pw", "password", "current-password")}
<input type="hidden" id="nhash" name="hash" value="{E(nt)}">
<input class="hp" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center">
<button type="submit" name="mode" value="pw">Sign in</button>
<button type="submit" name="mode" value="code" class="ghost">Send me a link or 6-digit code</button>
</div></form>
{REMEMBER_PAGE}""")


def check_email_page(email, nh="", note="", err=""):
    alert = f'<div class="alert" role="alert">{E(err)}</div>' if err else ""
    extra_note = f'<div class="alert" role="status">{E(note)}</div>' if note else ""
    return page("Check your email", f"""<h1>Check your email</h1>
{extra_note}<p>We sent a 6-digit sign-in code and a link to <b>{E(email)}</b> (good for {LINK_MINUTES} minutes, and reusable across your phone and tablet).</p>
{alert}<form method="post" action="/auth/code">
<input type="hidden" name="email" value="{E(email)}">
<input type="hidden" name="next" value="{E(nh)}">
<label for="cd">6-digit code from the email</label>
<input id="cd" class="codein" name="code" type="text" inputmode="numeric" pattern="[0-9 ]*" maxlength="10" required autocomplete="one-time-code" placeholder="123456">
<label for="npw">Save a password for next time <span class="muted">(optional, at least {MIN_PASSWORD_LEN} characters)</span></label>
{_pw_input("npw", "password", "new-password")}
<div><button type="submit">Sign in</button></div></form>
<div class="sep" style="display:flex;flex-wrap:wrap;gap:10px;align-items:center">
<form class="inline" method="post" action="/signin">
<input type="hidden" name="email" value="{E(email)}">
<input type="hidden" name="hash" value="{E(nh)}">
<input type="hidden" name="mode" value="code">
<button type="submit" class="ghost">Send a new 6-digit code</button>
</form>
<span class="muted">Check spam if nothing arrives, or <a href="/signin">use a different email</a>.</span>
</div>""")


@app.post("/signin")
def signin(request: Request, email: str = Form(""), password: str = Form(""), mode: str = Form("pw"),
           website: str = Form(""), hash: str = Form("")):
    if not same_origin(request):
        return Response("Bad origin", 403)
    nh = _clean_next(hash)
    email = norm(email)
    if website or not valid_email(email):
        return signin_form(email, hash=nh)
    with closing(db()) as con:
        r = con.execute("select status, pw_hash from readers where email = ?", (email,)).fetchone()
    if not r or r["status"] != "approved":
        if limited("ip:" + client_ip(request), 20, 3600):
            return page("Please wait", "<h1>Please wait a little</h1><p>Too many sign-in attempts. Try again in an hour.</p>")
        return request_form(email)

    pw = (password or "").strip()
    if mode != "code" and pw:
        if len(pw) > MAX_PASSWORD_LEN:
            return signin_form(email, hash=nh, err="That password is too long.")
        if limited("ip:" + client_ip(request), 30, 3600) or limited("pw:" + email, 12, 3600):
            return page("Please wait", "<h1>Please wait a little</h1><p>Too many password attempts. Try again in an hour, or use an email code.</p>")
        if r["pw_hash"]:
            if verify_password(pw, r["pw_hash"]):
                return _start_session_response(email, nh)
            return signin_form(email, hash=nh, err="That password did not match. Try again, or press 'Send me a link or 6-digit code' below to reset it.")
        # Reader has no password set yet: fall through to send a setup code with a clear explanation.

    if limited("ip:" + client_ip(request), 20, 3600) or limited("signin:" + email, 5, 3600):
        return page("Please wait", "<h1>Please wait a little</h1><p>Too many sign-in attempts. Try again in an hour.</p>")
    link_url, code = new_link_and_code(email, LINK_MINUTES, nh)
    if not send_email(
        email,
        f"Your sign-in code for {site_name()}: {code}",
        f"Your 6-digit sign-in code for {site_name()} is:\n\n    {code}\n\n"
        f"Type that code on the page you have open (for example on an iPad), or open this link directly:\n\n{link_url}\n\n"
        f"You can also save a password when you sign in so your browser remembers you next time. "
        f"This code and link expire in {LINK_MINUTES} minutes.",
    ):
        return page("Email not sent", f"<h1>We could not send the email</h1><p>The site could not send a sign-in code to <b>{E(email)}</b> just now. "
                    f"Please try again later, or ask {E(owner_name())} for help.</p>")
    first_note = ("No password was saved on your account yet, so what you typed was not saved. "
                  "Enter the 6-digit code from your email below and type the password you would like to save.") if (pw and not r["pw_hash"]) else ""
    return check_email_page(email, nh, note=first_note)


def request_form(email, name="", relation="", message="", note="", birth_name=""):
    return page(f"Request access: {site_name()}", f"""<h1>Ask to join</h1>
<p><b>{E(email)}</b> is not on the family list yet. Tell {E(owner_name())} who you are, and {E(owner_name())} will let you in.</p>{note}
<form method="post" action="/request"><input type="hidden" name="email" value="{E(email)}">
<label for="n">Your full name</label><input id="n" name="name" required maxlength="120" autocomplete="name" value="{E(name)}">
<label for="b">Your surname at birth, if different <span class="muted">(so we can find you in the tree)</span></label>
<input id="b" name="birth_name" maxlength="120" value="{E(birth_name)}">
<label for="r">How are you related? <span class="muted">({E(request_example())})</span></label>
<input id="r" name="relation" maxlength="300" value="{E(relation)}">
<label for="m">Anything else <span class="muted">(optional)</span></label><textarea id="m" name="message" rows="3" maxlength="1000">{E(message)}</textarea>
<input class="hp" name="website" tabindex="-1" autocomplete="off" aria-hidden="true"><button type="submit">Send my request</button></form>
<p class="muted" style="margin-top:16px">Wrong address? <a href="/signin">Go back</a>.</p>""")


@app.post("/request")
def request_access(request: Request, email: str = Form(""), name: str = Form(""), relation: str = Form(""),
                   message: str = Form(""), website: str = Form(""), birth_name: str = Form("")):
    if not same_origin(request):
        return Response("Bad origin", 403)
    email = norm(email)
    thanks = page("Request sent", f"<h1>Thank you</h1><p>Your request has gone to {E(owner_name())}. Once it is approved, "
                  "you will get an email with a link to the site.</p>")
    if website or not valid_email(email) or not name.strip():
        return thanks if website else request_form(email, name, relation, message, birth_name=birth_name)
    if limited("ip:" + client_ip(request), 20, 3600) or limited("request:" + email, 3, 86400):
        return thanks
    with closing(db()) as con:
        r = con.execute("select status from readers where email = ?", (email,)).fetchone()
        pending = con.execute("select 1 from requests where email = ? and status = 'pending'", (email,)).fetchone()
        tok = secrets.token_urlsafe(32)
        con.execute("insert into requests(email, name, relation, message, created, review_hash, birth_name) values(?,?,?,?,?,?,?)",
                    (email, name.strip()[:120], relation.strip()[:300], message.strip()[:1000], time.time(), h(tok), birth_name.strip()[:120]))
        if r and r["status"] in ("denied", "approved"):
            con.execute("update requests set status = ? where id = last_insert_rowid()", ("ignored" if r["status"] == "denied" else "duplicate",))
        con.commit()
    if r and r["status"] == "approved":
        send_email(email, f"Your sign-in link for {site_name()}", f"You already have access. Sign in here:\n\n{new_link(email, LINK_MINUTES)}")
    elif not r and not pending and ADMIN_EMAIL:
        send_email(ADMIN_EMAIL, f"Family site: {name.strip()} asks to join",
                   f"{name.strip()} <{email}> asks to join {site_name()}.\n\nRelation: {relation.strip() or '(not given)'}\n"
                   f"Surname at birth: {birth_name.strip() or '(same)'}\nIn the tree: {guess_text(name, birth_name)}\n"
                   f"Message: {message.strip() or '(none)'}\n\nApprove or deny: {BASE_URL}/review/{tok}\n\nAll requests: {BASE_URL}/admin")
    return thanks


@app.get("/auth/login")
def login_confirm(t: str = "", next: str = "", err: str = ""):
    # A button press is needed because email security scanners open links and would trigger sign-in automatically.
    nh = _clean_next(next)
    extra = f'<input type="hidden" name="next" value="{E(nh)}">' if nh else ""
    alert = f'<div class="alert" role="alert">{E(err)}</div>' if err else ""
    return page("Sign in", f"""<h1>{E(site_name())}</h1>
<p>Press <b>Sign in</b> to open the family history on this device (you stay signed in for a year). You may also save a password below so your browser remembers you without needing email links.</p>
{alert}<form method="post" action="/auth/login"><input type="hidden" name="t" value="{E(t)}">{extra}
<label for="lpw">Save a password for next time <span class="muted">(optional, at least {MIN_PASSWORD_LEN} characters)</span></label>
{_pw_input("lpw", "password", "new-password")}
<button type="submit">Sign in</button></form>""")


@app.post("/auth/login")
def login(request: Request, t: str = Form(""), next: str = Form(""), password: str = Form("")):
    if not same_origin(request):
        return Response("Bad origin", 403)
    if limited("ip:" + client_ip(request), 40, 3600):
        return page("Please wait", "<h1>Please wait a little</h1><p>Too many sign-in attempts. Try again in an hour.</p>")
    nh = _clean_next(next)
    pw = (password or "").strip()
    if pw and (len(pw) < MIN_PASSWORD_LEN or len(pw) > MAX_PASSWORD_LEN):
        return login_confirm(t=t, next=nh, err=f"Please choose a password between {MIN_PASSWORD_LEN} and {MAX_PASSWORD_LEN} characters, or leave it blank.")
    now = time.time()
    with closing(db()) as con:
        row = con.execute(
            "select l.email, l.uses from links l join readers r on r.email = l.email "
            "where l.hash = ? and l.expires > ? and l.uses < ? and r.status = 'approved'",
            (h(t), now, LINK_MAX_USES),
        ).fetchone()
        if not row:
            return page("Link expired", "<h1>That link has expired</h1><p>Sign-in links expire after a while.</p><a class=btn href='/signin'>Sign in or send a new code</a>")
        new_uses = int(row["uses"] or 0) + 1
        con.execute("update links set used = coalesce(used, ?), uses = ? where hash = ?", (now, new_uses, h(t)))
        if pw:
            con.execute("update readers set pw_hash = ? where email = ?", (hash_password(pw), row["email"]))
            con.execute("update links set expires = ? where email = ? and expires > ?", (now, row["email"], now))
            con.execute("delete from sessions where email = ?", (row["email"],))
        con.commit()
    return _start_session_response(row["email"], nh)


@app.post("/auth/code")
def login_with_code(request: Request, email: str = Form(""), code: str = Form(""), password: str = Form(""), next: str = Form("")):
    if not same_origin(request):
        return Response("Bad origin", 403)
    nh = _clean_next(next)
    email = norm(email)
    digits = re.sub(r"\D+", "", code or "")
    pw = (password or "").strip()
    if not valid_email(email):
        return signin_form(email, hash=nh)
    if limited("ip:" + client_ip(request), 30, 3600):
        return page("Please wait", "<h1>Please wait a little</h1><p>Too many code attempts. Try again in an hour.</p>")
    if len(digits) != 6:
        return check_email_page(email, nh, err="Please enter all 6 digits of the code from your email.")
    if limited("code:" + email, 10, 3600):
        return page("Please wait", "<h1>Please wait a little</h1><p>Too many code attempts. Try again in an hour.</p>")
    if pw and (len(pw) < MIN_PASSWORD_LEN or len(pw) > MAX_PASSWORD_LEN):
        return check_email_page(email, nh, err=f"Please choose a password between {MIN_PASSWORD_LEN} and {MAX_PASSWORD_LEN} characters, or leave it blank.")
    now = time.time()
    ch = h(f"{email}:{digits}")
    with closing(db()) as con:
        row = con.execute(
            "select l.hash, l.uses from links l join readers r on r.email = l.email "
            "where l.email = ? and l.code_hash = ? and l.expires > ? and l.uses < ? and l.failed_uses < ? and r.status = 'approved'",
            (email, ch, now, LINK_MAX_USES, CODE_MAX_FAILS),
        ).fetchone()
        if not row:
            con.execute("update links set failed_uses = failed_uses + 1 where email = ? and code_hash is not null and expires > ?", (email, now))
            con.execute("update links set code_hash = null where email = ? and failed_uses >= ?", (email, CODE_MAX_FAILS))
            con.commit()
            return check_email_page(email, nh, err="That 6-digit code did not match or has expired. Check the latest email or press 'Send a new 6-digit code' below.")
        con.execute("update links set used = coalesce(used, ?), uses = ? where hash = ?", (now, int(row["uses"] or 0) + 1, row["hash"]))
        if pw:
            con.execute("update readers set pw_hash = ? where email = ?", (hash_password(pw), email))
            con.execute("update links set expires = ? where email = ? and expires > ?", (now, email, now))
            con.execute("delete from sessions where email = ?", (email,))
        con.commit()
    return _start_session_response(email, nh)


@app.post("/api/password")
def set_password_api(request: Request, password: str = Form(""), current_password: str = Form("")):
    r = reader_for(request)
    if not r:
        return Response("Please sign in again.", 401)
    if not same_origin(request):
        return Response("Bad origin", 403)
    if limited("ip:" + client_ip(request), 20, 3600) or limited("pwchg:" + r["email"], 10, 3600):
        return Response("Too many password changes; please wait an hour.", 429)
    if r.get("pw_hash"):
        cur = (current_password or "").strip()
        if not verify_password(cur, r["pw_hash"]):
            return Response("Please enter your current password first (or sign out and use a 6-digit email code to reset it).", 400)
    pw = (password or "").strip()
    if len(pw) < MIN_PASSWORD_LEN or len(pw) > MAX_PASSWORD_LEN:
        return Response(f"Please choose a password of at least {MIN_PASSWORD_LEN} characters.", 400)
    tok = _session_token(request)
    cur_hash = h(tok) if tok else ""
    now = time.time()
    with closing(db()) as con:
        con.execute("update readers set pw_hash = ? where email = ?", (hash_password(pw), r["email"]))
        con.execute("update links set expires = ? where email = ? and expires > ?", (now, r["email"], now))
        con.execute("delete from sessions where email = ? and hash != ?", (r["email"], cur_hash))
        con.commit()
    return {"ok": True}


def _do_signout(request: Request):
    for c_name in {COOKIE, LEGACY_COOKIE}:
        tok = request.cookies.get(c_name)
        if tok:
            with closing(db()) as con:
                con.execute("delete from sessions where hash = ?", (h(tok),))
                con.commit()
    resp = page("Signed out", "<h1>You are signed out</h1><a class=btn href='/signin'>Sign in again</a>",
                headers={"Cache-Control": "private, no-store"})
    resp.delete_cookie(COOKIE, path="/")
    if COOKIE != LEGACY_COOKIE:
        resp.delete_cookie(LEGACY_COOKIE, path="/")
    return resp


@app.post("/auth/signout")
def signout_post(request: Request):
    if not same_origin(request):
        return Response("Bad origin", 403)
    return _do_signout(request)


@app.get("/auth/signout")
def signout(request: Request):
    sfs = (request.headers.get("sec-fetch-site") or "").lower()
    has_src = bool(request.headers.get("origin") or request.headers.get("referer"))
    if sfs == "cross-site" or (has_src and not same_origin(request)):
        return page("Sign out", '<h1>Sign out?</h1><form method="post" action="/auth/signout"><button type="submit">Sign out</button></form>',
                    headers={"Cache-Control": "private, no-store"})
    return _do_signout(request)


@app.get("/auth/check")
def check(request: Request):
    """Caddy forward_auth target. 2xx lets the request through; anything else is returned to the browser."""
    if reader_for(request):
        return Response(status_code=204)
    uri = request.headers.get("x-forwarded-uri", "/")
    if uri.startswith(("/data/", "/api/", "/img/", "/pimg/")):
        return Response("Sign in first", 401)
    return RedirectResponse("/signin?next=" + quote(uri), 302)


# ---------- private data ----------

_priv = {"mtime": 0, "data": None}


def private_data():
    path = os.path.join(PRIVATE_DIR, "private.json")
    m = os.path.getmtime(path) if os.path.exists(path) else 0
    if m != _priv["mtime"] or _priv["data"] is None:
        with _data_lock:
            m2 = os.path.getmtime(path) if os.path.exists(path) else 0
            if m2 != _priv["mtime"] or _priv["data"] is None:
                if m2:
                    try:
                        with open(path, encoding="utf-8") as f:
                            _priv["data"] = json.load(f)
                        _priv["mtime"] = m2
                    except (OSError, ValueError):
                        if _priv["data"] is not None:
                            return _priv["data"]
                        return {"people": {}, "fams": {}, "images": {}, "graph": {}, "living": [], "audience": {}, "names": {}}
                else:
                    _priv["data"] = {"people": {}, "fams": {}, "images": {}, "graph": {}, "living": [], "audience": {}, "names": {}}
                    _priv["mtime"] = 0
    return _priv["data"]


def close_family(reader):
    """Everyone (living or deceased) within the grandparents rule of the reader and the reader's spouses:
    their ancestors and descendants, descendants of their parents and grandparents, and spouses of all of these."""
    me, g = reader.get("person"), private_data()["graph"]
    if not me or me not in g:
        return set()
    seeds = {me} | {s for s in g[me]["s"] if s in g}
    anc = set()

    def ancestors(k):
        for p in g[k]["p"]:
            if p in g and p not in anc:
                anc.add(p)
                ancestors(p)
    for s in seeds:
        ancestors(s)
    tops = set(seeds)
    frontier = set(seeds)
    for _ in range(2):
        frontier = {p for k in frontier for p in g[k]["p"] if p in g}
        tops |= frontier
    desc = set()
    stack = list(tops)
    while stack:
        k = stack.pop()
        if k in desc:
            continue
        desc.add(k)
        stack += [c for c in g[k]["c"] if c in g and c not in desc]
    core = anc | desc
    core |= {s for k in list(core) for s in g[k]["s"] if s in g}
    return core


def visible_living(reader):
    """The grandparents rule, applied to the reader and the reader's spouses: living people who are their ancestors
    or descendants, descendants of their parents and grandparents, and spouses of all of these. The admin sees everyone."""
    living = set(private_data()["living"])
    if ADMIN_EMAIL and reader.get("email") == ADMIN_EMAIL:
        return living
    return close_family(reader) & living


def _curated_item_visible(item, close, vis, req_lv_map, d_aud):
    pids = item.get("_priv_pids") or item.get("people") or ([item["person"]] if item.get("person") else [])
    if isinstance(pids, dict):
        pids = list(pids.keys())
    req = item.get("_req_living") or []
    if req and not (set(req) <= vis):
        return False
    if not pids:
        return False
    for pid in pids:
        if pid in close:
            aud = set(d_aud.get(pid, []))
            if pid in vis or not aud or (aud & vis):
                req_p = req_lv_map.get(pid)
                if not req_p or (set(req_p) <= vis):
                    return True
    return False


def _strip_priv_meta(item):
    if not isinstance(item, dict):
        return item
    return {k: v for k, v in item.items() if k not in ("_priv_pids", "_req_living", "_img_keys")}


def private_for(reader):
    d = private_data()
    is_admin = bool(ADMIN_EMAIL and reader.get("email") == ADMIN_EMAIL)
    living = set(d["living"])
    close = set() if is_admin else close_family(reader)
    vis = living if is_admin else (close & living)
    req_lv = d.get("required_living") or {}
    d_aud = d.get("audience") or {}
    people = {}
    for k, v in d["people"].items():
        if is_admin:
            people[k] = v
        elif k in vis:
            people[k] = v
        elif k not in living and k in close and (set(d_aud.get(k, [])) & vis):
            req_k = req_lv.get(k)
            if not req_k or (set(req_k) <= vis):
                people[k] = v
    # A private family record is shown only when all of its living members are visible to the reader.
    members = {}
    for k, p in d["people"].items():
        for f in p.get("fams", []) if k in living else []:
            members.setdefault(f, set()).add(k)
    fams = {f: v for f, v in d["fams"].items() if is_admin or (bool(members.get(f)) and members[f] <= vis)}
    imgs = set(d["images"]) if is_admin else {i for p in people.values() for i in p.get("img", [])}
    out = {"people": people, "fams": fams, "images": {}}
    for section in ("stories", "neighborhoods", "curiosities", "service", "signatures"):
        raw_sec = d.get(section) or []
        if not raw_sec:
            continue
        allowed_items = []
        for item in raw_sec:
            if is_admin or _curated_item_visible(item, close, vis, req_lv, d_aud):
                clean = _strip_priv_meta(item)
                allowed_items.append(clean)
                for ik in item.get("_img_keys") or []:
                    imgs.add(ik)
                if clean.get("img"):
                    imgs.add(clean["img"])
                for ik in clean.get("imgs") or []:
                    imgs.add(ik)
                for stop in clean.get("stops") or []:
                    for ik in stop.get("imgs") or []:
                        imgs.add(ik)
        if allowed_items:
            for it in allowed_items:
                it.pop("_img_keys", None)
            out[section] = allowed_items
    img_req = d.get("image_required_living") or {}
    out["images"] = {
        k: v for k, v in d["images"].items()
        if k in imgs and (is_admin or not img_req.get(k) or set(img_req[k]) <= vis)
    }
    return out


@app.get("/api/me")
def me(request: Request):
    r = reader_for(request)
    if not r:
        return JSONResponse({}, 401)
    # A reader not yet linked to a person reads the site from its root person, by name, never from the admin's person
    # as if it were their own (Ryan, 23 November 2026: every page from the perspective of the person viewing it).
    return {"email": r["email"], "name": r["name"], "anchor": r["person"] or public_data().get("root"), "self": bool(r["person"]),
            "admin": r["email"] == ADMIN_EMAIL, "has_password": bool(r.get("pw_hash"))}


def visible_memories_for(reader, allowed_priv_people):
    """Approved family memories visible to this reader: public non-recent deceased people plus allowed close-family people."""
    is_admin = bool(ADMIN_EMAIL and reader.get("email") == ADMIN_EMAIL)
    pub_p = (public_data().get("people") or {})
    priv_d = private_data()
    priv_living = set(priv_d.get("living") or [])
    priv_aud = priv_d.get("audience") or {}
    out = {}
    with closing(db()) as con:
        rows = con.execute(
            "select id, name, email, person, prompt, message, file, file_type, audio, audio_type, created "
            "from contributions where shared = 1 order by created asc"
        ).fetchall()
    for row in rows:
        pid = row["person"]
        if not is_admin:
            is_pub_non_recent = (
                pid in pub_p
                and not pub_p[pid].get("lv")
                and not pub_p[pid].get("rc")
                and not priv_aud.get(pid)
                and pid not in priv_living
            )
            if not is_pub_non_recent and pid not in allowed_priv_people:
                continue
        item = {
            "id": row["id"],
            "who": (row["name"] or "").strip() or "Family member",
            "date": time.strftime("%d %b %Y", time.localtime(row["created"] or time.time())).lstrip("0"),
            "message": row["message"] if row["message"] != "(Voice memory)" else "",
        }
        if row["prompt"]:
            item["prompt"] = row["prompt"]
        if row["file"] and (row["file_type"] or "").startswith("image/"):
            item["img"] = f"api/mfile/{row['id']}/photo"
        elif row["file"]:
            item["doc"] = f"api/mfile/{row['id']}/photo"
        if row["audio"]:
            item["audio"] = f"api/mfile/{row['id']}/audio"
            item["audio_type"] = row["audio_type"] or "audio/webm"
        out.setdefault(pid, []).append(item)
    return out


@app.get("/api/private")
def api_private(request: Request):
    r = reader_for(request)
    if not r:
        return JSONResponse({}, 401)
    payload = private_for(r)
    mems = visible_memories_for(r, set(payload.get("people") or {}))
    if mems:
        payload = dict(payload, memories=mems)
    return JSONResponse(payload, headers={"Cache-Control": "private, no-store"})


MEDIA_SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; sandbox",
}


@app.get("/api/mfile/{cid}/{kind}")
def memory_file(cid: int, kind: str, request: Request):
    r = reader_for(request)
    if not r:
        return Response(status_code=401)
    if kind not in ("photo", "audio"):
        return Response(status_code=404)
    with closing(db()) as con:
        row = con.execute("select person, file, file_type, audio, audio_type, shared from contributions where id = ?", (cid,)).fetchone()
    if not row:
        return Response(status_code=404)
    is_admin = bool(ADMIN_EMAIL and r.get("email") == ADMIN_EMAIL)
    if not is_admin:
        if not row["shared"]:
            return Response(status_code=404)
        pid = row["person"]
        pub_p = (public_data().get("people") or {})
        priv_d = private_data()
        priv_living = set(priv_d.get("living") or [])
        priv_aud = priv_d.get("audience") or {}
        allowed_priv = set(private_for(r).get("people") or {})
        is_pub_non_recent = (
            pid in pub_p
            and not pub_p[pid].get("lv")
            and not pub_p[pid].get("rc")
            and not priv_aud.get(pid)
            and pid not in priv_living
        )
        if not is_pub_non_recent and pid not in allowed_priv:
            return Response(status_code=404)
    fname = row["file"] if kind == "photo" else row["audio"]
    mtype = row["file_type"] if kind == "photo" else row["audio_type"]
    if not fname or "/" in fname or ".." in fname:
        return Response(status_code=404)
    path = os.path.join(DATA_DIR, "uploads", fname)
    if not os.path.isfile(path):
        return Response(status_code=404)
    hdrs = dict(MEDIA_SEC_HEADERS, **{"Cache-Control": "private, no-cache"})
    if mtype == "application/pdf":
        hdrs["Content-Disposition"] = f'attachment; filename="memory-{cid}.pdf"'
    return FileResponse(path, media_type=mtype or "application/octet-stream", headers=hdrs)


@app.get("/pimg/{name}")
def pimg(name: str, request: Request):
    r = reader_for(request)
    if not r:
        return Response(status_code=401)
    key = name.split(".")[0].removesuffix("_t")
    if key not in private_for(r)["images"] or "/" in name or ".." in name:
        return Response(status_code=404)
    path = os.path.join(PRIVATE_DIR, "img", name)
    if not os.path.isfile(path):  # listed in private.json but not copied up yet
        return Response(status_code=404)
    hdrs = dict(MEDIA_SEC_HEADERS, **{"Cache-Control": "private, no-cache"})
    return FileResponse(path, headers=hdrs)


# ---------- contributions from relatives ----------

UPLOAD_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
                "image/heic": ".heic", "image/heif": ".heif", "application/pdf": ".pdf"}
AUDIO_TYPES = {"audio/webm": ".webm", "video/webm": ".webm", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
               "audio/aac": ".m4a", "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/ogg": ".ogg",
               "audio/wav": ".wav", "audio/x-wav": ".wav"}
MAX_UPLOAD = 15 * 1024 * 1024
DANGEROUS_UPLOAD_PREFIX = re.compile(rb"^\s*(?:<!doctype|<html|<script|<svg|<\?xml|<iframe|<body|<meta|javascript:)", re.I)


def _base_mime(ct):
    return (ct or "").split(";", 1)[0].strip().lower()


def _looks_like_active_markup(data):
    return bool(data and DANGEROUS_UPLOAD_PREFIX.match(data[:512]))


def _sanitize_image_bytes(data, ftype):
    """Strip EXIF GPS and camera serial metadata from real raster uploads while keeping orientation."""
    if ftype not in ("image/jpeg", "image/png", "image/webp"):
        return data
    is_real_magic = (
        data.startswith(b"\xff\xd8\xff")
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or (len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )
    if not is_real_magic:
        return data
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            im = ImageOps.exif_transpose(im)
            out = io.BytesIO()
            fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[ftype]
            save_kw = {"quality": 90} if fmt in ("JPEG", "WEBP") else {}
            if fmt == "JPEG" and im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.save(out, format=fmt, **save_kw)
            return out.getvalue()
    except Exception:
        return data


def person_name(pid):
    d = private_data()
    if pid in d.get("names", {}):
        return d["names"][pid]
    return (public_data().get("people") or {}).get(pid, {}).get("n") or pid


def _store_contribution_sync(r, person, stored_msg, prompt, ftype, data, atype, adata):
    if limited("contrib:" + r["email"], 20, 86400):
        return None, None, None, "rate"
    if ftype and data is not None:
        data = _sanitize_image_bytes(data, ftype)
    fname = aname = None
    with closing(db()) as con:
        cur = con.execute(
            "insert into contributions(email, name, person, message, file_type, created, prompt, audio_type, shared) "
            "values(?,?,?,?,?,?,?,?,0)",
            (r["email"], r["name"], person, stored_msg, ftype, time.time(), prompt or None, atype),
        )
        cid = cur.lastrowid
        if ftype or atype:
            os.makedirs(os.path.join(DATA_DIR, "uploads"), exist_ok=True)
        if ftype:
            fname = f"{cid}{UPLOAD_TYPES[ftype]}"
            with open(os.path.join(DATA_DIR, "uploads", fname), "wb") as fh:
                fh.write(data)
            con.execute("update contributions set file = ? where id = ?", (fname, cid))
        if atype:
            aname = f"{cid}-voice{AUDIO_TYPES[atype]}"
            with open(os.path.join(DATA_DIR, "uploads", aname), "wb") as fh:
                fh.write(adata)
            con.execute("update contributions set audio = ? where id = ?", (aname, cid))
        con.commit()
    pname = person_name(person) if ADMIN_EMAIL else person
    return fname, aname, pname, None


@app.post("/api/contribute")
async def contribute(request: Request, background_tasks: BackgroundTasks,
                     message: str = Form(""), person: str = Form(""), prompt: str = Form(""),
                     photo: Optional[UploadFile] = File(None), audio: Optional[UploadFile] = File(None)):
    r = await run_in_threadpool(reader_for, request)
    if not r:
        return Response("Please sign in again.", 401)
    if not same_origin(request):
        return Response("Bad origin", 403)
    message = message.strip()[:5000]
    prompt = prompt.strip()[:400]
    has_audio_in = audio is not None and bool(audio.filename)
    if (not message and not has_audio_in) or not re.fullmatch(r"I\d+", person or ""):
        return Response("Please write something or record a voice memory first.", 400)
    ftype = data = None
    if photo is not None and photo.filename:
        ftype = _base_mime(photo.content_type)
        if ftype not in UPLOAD_TYPES:
            return Response("Please send a photo (JPEG, PNG, HEIC) or a PDF.", 400)
        data = await photo.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            return Response("That file is over 15 MB; please send a smaller one.", 400)
        if _looks_like_active_markup(data):
            return Response("Please send a valid photo or PDF file.", 400)
    atype = adata = None
    if has_audio_in:
        atype = _base_mime(audio.content_type)
        if atype not in AUDIO_TYPES:
            return Response("Please record or upload a standard audio clip (M4A, MP3, WebM, WAV, or OGG).", 400)
        adata = await audio.read(MAX_UPLOAD + 1)
        if len(adata) > MAX_UPLOAD:
            return Response("That audio recording is over 15 MB; please record a shorter clip.", 400)
        if _looks_like_active_markup(adata):
            return Response("Please record or upload a valid audio clip.", 400)
    stored_msg = message or "(Voice memory)"
    fname, aname, pname, err = await run_in_threadpool(
        _store_contribution_sync, r, person, stored_msg, prompt, ftype, data, atype, adata
    )
    if err == "rate":
        return Response("That is a lot for one day; please send the rest tomorrow.", 429)
    who = r["name"] or r["email"]
    if ADMIN_EMAIL:
        prompt_line = f"Prompt: {prompt}\n\n" if prompt else ""
        attach_bits = []
        if fname:
            attach_bits.append("A file is attached on the site.")
        if aname:
            attach_bits.append("A voice recording is attached on the site.")
        attach_str = (" ".join(attach_bits) + " ") if attach_bits else ""
        subj = f"Family site: {who} wrote about {pname}"
        body = (f"{who} <{r['email']}> wrote about {pname} ({person}):\n\n{prompt_line}{stored_msg}\n\n"
                f"{attach_str}See it on the admin page: {BASE_URL}/admin#contributions")
        if background_tasks is not None:
            background_tasks.add_task(send_email, ADMIN_EMAIL, subj, body)
        else:
            await run_in_threadpool(send_email, ADMIN_EMAIL, subj, body)
    return {"ok": True}


@app.get("/admin/audio/{cid}")
def admin_audio(cid: int, request: Request):
    if not admin_or_none(request):
        return Response(status_code=403)
    with closing(db()) as con:
        row = con.execute("select audio, audio_type from contributions where id = ?", (cid,)).fetchone()
    if not row or not row["audio"]:
        return Response(status_code=404)
    hdrs = dict(MEDIA_SEC_HEADERS, **{"Cache-Control": "private, no-store",
                                      "Content-Disposition": f'inline; filename="voice-{cid}{os.path.splitext(row["audio"])[1]}"'})
    return FileResponse(os.path.join(DATA_DIR, "uploads", row["audio"]), media_type=row["audio_type"] or "audio/webm", headers=hdrs)


@app.post("/admin/share/{cid}")
def admin_share(cid: int, request: Request):
    if not admin_or_none(request) or not same_origin(request):
        return Response("Forbidden", 403)
    with closing(db()) as con:
        con.execute("update contributions set shared = case shared when 1 then 0 else 1 end where id = ?", (cid,))
        con.commit()
    return RedirectResponse("/admin#contributions", 303)


@app.get("/admin/upload/{cid}")
def admin_upload(cid: int, request: Request):
    if not admin_or_none(request):
        return Response(status_code=403)
    with closing(db()) as con:
        row = con.execute("select file, file_type from contributions where id = ?", (cid,)).fetchone()
    if not row or not row["file"]:
        return Response(status_code=404)
    hdrs = dict(MEDIA_SEC_HEADERS, **{"Cache-Control": "private, no-store",
                                      "Content-Disposition": f'inline; filename="contribution-{cid}{os.path.splitext(row["file"])[1]}"'})
    return FileResponse(os.path.join(DATA_DIR, "uploads", row["file"]), media_type=row["file_type"], headers=hdrs)


@app.post("/admin/contrib/{cid}")
def admin_contrib(cid: int, request: Request):
    if not admin_or_none(request) or not same_origin(request):
        return Response("Forbidden", 403)
    with closing(db()) as con:
        con.execute("update contributions set status = case status when 'new' then 'entered' else 'new' end where id = ?", (cid,))
        con.commit()
    return RedirectResponse("/admin#contributions", 303)


# ---------- admin ----------

def admin_or_none(request):
    r = reader_for(request)
    return r if r and r["email"] == ADMIN_EMAIL else None


def _tokens(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", s)


def guess_people(name, birth_name=""):
    """Living people in the tree whose first given name and surname match what the requester typed. The
    surname may be the last word of the name, the surname at birth, or a spouse's surname in the tree. The
    admin still confirms the choice, because the linked person is where the site opens and decides which
    living relatives the reader sees."""
    t = _tokens(name)
    if len(t) < 2:
        return []
    given, surnames = t[0], {t[-1]} | set(_tokens(birth_name)[-1:])
    d = private_data()
    names, graph = d.get("names", {}), d.get("graph", {})
    out = []
    for k, n in names.items():
        nt = _tokens(n)
        if len(nt) < 2 or nt[0] != given:
            continue
        sp_surnames = {_tokens(names[s])[-1] for s in graph.get(k, {}).get("s", []) if s in names and _tokens(names[s])}
        if nt[-1] in surnames or (sp_surnames & surnames):
            out.append(k)
    return out


def single_guess(name, birth_name=""):
    g = guess_people(name, birth_name)
    return g[0] if len(g) == 1 else ""


def guess_text(name, birth_name=""):
    g = guess_people(name, birth_name)
    if not g:
        return "no living person of that name; choose by hand"
    return ("probably " if len(g) == 1 else "one of ") + ", ".join(f"{person_name(k)} [{k}]" for k in g)


def guess_note(name, birth_name=""):
    g = guess_people(name, birth_name)
    if len(g) == 1:
        return f"<p class=muted>Chosen from the name: {E(person_name(g[0]))} [{E(g[0])}]. Change it if that is wrong.</p>"
    if g:
        return f"<p class=muted>More than one person has that name: {E(', '.join(person_name(k) + ' [' + k + ']' for k in g))}. Choose one.</p>"
    return "<p class=muted>No living person in the tree has that name. Choose them by hand, or leave them not linked.</p>"


def person_options(selected=""):
    d = private_data()
    names = dict(d.get("names", {}))
    for k, p in (public_data().get("people") or {}).items():
        if p.get("n"):
            names.setdefault(k, f"{p['n']} ({p.get('by') or '?'}–{p.get('dy') or '?'})")
    living = set(d["living"])
    opts = sorted(names.items(), key=lambda kv: (kv[0] not in living, kv[1]))
    return "<option value=''>(not linked: sees no living relatives)</option>" + "".join(
        f"<option value='{E(k)}'{' selected' if k == selected else ''}>{E(v)}{' (living)' if k in living else ''} [{E(k)}]</option>" for k, v in opts)


def decide(email, name, decision, person, password=""):
    """Record the decision; on approval, email the welcome link and 6-digit setup code.

    Returns the welcome link if that email could not be sent, so the admin page
    can show it for the admin to pass on by hand; otherwise None.
    """
    now = time.time()
    pw = (password or "").strip()
    pw_h = hash_password(pw) if MIN_PASSWORD_LEN <= len(pw) <= MAX_PASSWORD_LEN else None
    with closing(db()) as con:
        con.execute("insert into readers(email, name, person, status, created, decided, pw_hash) values(?,?,?,?,?,?,?) "
                    "on conflict(email) do update set status = excluded.status, person = excluded.person, "
                    "name = coalesce(excluded.name, readers.name), decided = excluded.decided, "
                    "pw_hash = coalesce(excluded.pw_hash, readers.pw_hash)",
                    (email, name, person or None, decision, now, now, pw_h))
        con.execute("update requests set status = ? where email = ? and status = 'pending'", (decision, email))
        con.commit()
    if decision == "approved":
        link, code = new_link_and_code(email, WELCOME_LINK_DAYS * 1440)
        pw_note = (f"\n{owner_name()} also set an initial password for you, so you can sign in anytime at {BASE_URL} with your email and password.\n"
                   if pw_h else f"\nWhen you open the link (or type your 6-digit code {code}), you can save a password so your phone, tablet, or computer remembers you.\n")
        if not send_email(email, f"You're in: {site_name()}",
                          f"Hello {name or ''},\n\n{owner_name()} has added you to {site_name()}. Use this link to sign in (good for {WELCOME_LINK_DAYS} days across your devices):\n\n"
                          f"{link}\n{pw_note}\nWhenever you visit {BASE_URL}, sign in with your email and password, or leave the password blank to get a fresh 6-digit code."):
            return link
    return None


def email_failed_page(email, link):
    return page("Approved, email not sent", f"""<h1>Approved, but the email was not sent</h1>
<p><b>{E(email)}</b> can now use the site, but the welcome email could not be sent (the app's log has the reason).
Send them this sign-in link yourself. It works across their devices (up to {LINK_MAX_USES} uses) for {WELCOME_LINK_DAYS} days:</p>
<p><label for="flink">Welcome sign-in link</label><input id="flink" readonly value="{E(link)}" onclick="this.select()"></p><a href='/admin'>Admin page</a>""",
                headers={"Cache-Control": "private, no-store"})


@app.get("/review/{tok}")
def review(tok: str, request: Request):
    if not admin_or_none(request):
        safe_tok = re.sub(r"[^\w-]", "", tok or "")
        return RedirectResponse(f"/signin?next=/review/{safe_tok}", 302)
    hdrs = {"Cache-Control": "private, no-store"}
    with closing(db()) as con:
        q = con.execute("select * from requests where review_hash = ?", (h(tok),)).fetchone()
    if not q:
        return page("Not found", "<h1>Request not found</h1>", headers=hdrs)
    if q["status"] != "pending":
        return page("Already decided", f"<h1>Already decided</h1><p>{E(q['email'])}: {E(q['status'])}.</p><a href='/admin'>Admin page</a>", headers=hdrs)
    if q["created"] and q["created"] < time.time() - REVIEW_MAX_DAYS * 86400:
        return page("Review link expired", f"<h1>Review link expired</h1><p>Open the <a href='/admin'>Admin page</a> to approve or deny {E(q['email'])}.</p>", headers=hdrs)
    return page("Review request", f"""<h1>{E(q['name'])} asks to join</h1><p><b>{E(q['email'])}</b></p>
<p>Surname at birth: {E(q['birth_name'] or '(same)')}</p><p>Relation: {E(q['relation'] or '(not given)')}</p><p>{E(q['message'] or '')}</p>
<form method="post" action="/review/{E(tok)}"><label for="p">Who are they in the tree? The site opens on this person, and it decides which living relatives they see.</label>
<select id="p" name="person">{person_options(single_guess(q['name'], q['birth_name']))}</select>{guess_note(q['name'], q['birth_name'])}
<button name="decision" value="approved" type="submit">Approve</button> <button class="ghost" name="decision" value="denied" type="submit">Deny</button></form>
<p class="muted" style="margin-top:14px">Denying sends nothing, and later requests from this address will not email you.</p>""", headers=hdrs)


@app.post("/review/{tok}")
def review_post(tok: str, request: Request, decision: str = Form(""), person: str = Form("")):
    if not admin_or_none(request) or not same_origin(request):
        return Response("Forbidden", 403)
    if decision not in ("approved", "denied"):
        return Response("Bad request", 400)
    now = time.time()
    with closing(db()) as con:
        q = con.execute("select * from requests where review_hash = ? and status = 'pending'", (h(tok),)).fetchone()
    if not q:
        return review(tok, request)
    if q["created"] and q["created"] < now - REVIEW_MAX_DAYS * 86400:
        return page("Review link expired", f"<h1>Review link expired</h1><p>Open the <a href='/admin'>Admin page</a> to approve or deny {E(q['email'])}.</p>",
                    headers={"Cache-Control": "private, no-store"})
    unsent = decide(q["email"], q["name"], decision, person)
    if unsent:
        return email_failed_page(q["email"], unsent)
    return page("Done", f"<h1>{'Approved' if decision == 'approved' else 'Denied'}</h1><p>{E(q['email'])}</p><a href='/admin'>Admin page</a>",
                headers={"Cache-Control": "private, no-store"})


@app.get("/admin")
def admin(request: Request):
    if not admin_or_none(request):
        return RedirectResponse("/signin?next=/admin", 302)
    with closing(db()) as con:
        reqs = con.execute("select * from requests where status = 'pending' order by created").fetchall()
        readers = con.execute("select r.*, (select max(seen) from sessions s where s.email = r.email) seen from readers r order by status, email").fetchall()
        contribs = con.execute("select * from contributions order by status = 'entered', created desc limit 200").fetchall()
    names = {**private_data().get("names", {})}
    rq = "".join(f"""<tr><td><b>{E(q['name'])}</b><br>{E(q['email'])}</td><td>{E(q['relation'] or '')}<br><span class=muted>{E(q['message'] or '')}</span></td>
<td><form method="post" action="/admin/decide"><input type="hidden" name="email" value="{E(q['email'])}"><input type="hidden" name="name" value="{E(q['name'])}">
<label for="reqp-{q['id']}" class="muted" style="margin:0 0 4px">Tree person</label>
<select id="reqp-{q['id']}" name="person">{person_options(single_guess(q['name'], q['birth_name']))}</select>{guess_note(q['name'], q['birth_name'])}<button name="decision" value="approved">Approve</button> <button class="ghost" name="decision" value="denied">Deny</button></form></td></tr>""" for q in reqs)
    rd = "".join(f"""<tr><td>{E(r['name'] or '')}<br>{E(r['email'])}</td><td>{E(r['status'])}{' · password set' if r['pw_hash'] else ''}</td><td>{E(r['person'] or '')}</td>
<td>{time.strftime('%Y-%m-%d', time.localtime(r['seen'])) if r['seen'] else ''}</td><td>{'' if r['email'] == ADMIN_EMAIL else f'''<form class="inline" method="post" action="/admin/relink" style="margin-right:6px">
<input type="hidden" name="email" value="{E(r['email'])}">
<input name="person" value="{E(r['person'] or '')}" placeholder="I..." aria-label="Tree ID for {E(r['email'])}" style="width:92px;display:inline-block;padding:4px 8px;min-height:38px">
<button class="ghost" type="submit">Update ID</button></form><form class="inline" method="post" action="/admin/decide">
<input type="hidden" name="email" value="{E(r['email'])}"><input type="hidden" name="person" value="{E(r['person'] or '')}">
<button class="ghost" name="decision" value="{'denied' if r['status'] == 'approved' else 'approved'}">{'Remove' if r['status'] == 'approved' else 'Approve'}</button></form>'''}</td></tr>""" for r in readers)

    def _contrib_row(c):
        dt = time.strftime("%Y-%m-%d", time.localtime(c["created"]))
        pr = f'<div class=muted><i>{E(c["prompt"])}</i></div>' if c["prompt"] else ""
        fl = f'<br><a href="/admin/upload/{c["id"]}" target="_blank" rel="noopener">Open the attached file</a>' if c["file"] else ""
        au = f'<br><audio controls preload="none" src="/admin/audio/{c["id"]}" style="margin-top:6px;max-width:260px;height:40px"></audio>' if c["audio"] else ""
        sh_cls = "ghost" if c["shared"] else ""
        sh_lbl = "Shown on site (hide)" if c["shared"] else "Show on site"
        st_cls = "ghost" if c["status"] == "entered" else ""
        st_lbl = "Entered (undo)" if c["status"] == "entered" else "Mark entered"
        return (
            f"<tr><td>{E(c['name'] or '')}<br><span class=muted>{E(c['email'])}<br>{dt}</span></td>"
            f"<td>{E(person_name(c['person']))}<br><span class=muted>{E(c['person'])}</span></td>"
            f'<td style="white-space:pre-wrap">{pr}{E(c["message"])}{fl}{au}</td>'
            f'<td style="white-space:nowrap"><form class="inline" method="post" action="/admin/share/{c["id"]}"><button class="{sh_cls}">{sh_lbl}</button></form> '
            f'<form class="inline" method="post" action="/admin/contrib/{c["id"]}"><button class="{st_cls}">{st_lbl}</button></form></td></tr>'
        )
    cb = "".join(_contrib_row(c) for c in contribs) or "<tr><td colspan=4 class=muted>None yet.</td></tr>"
    return page("Admin", f"""<h1>Family site admin</h1><h2>Waiting for you ({len(reqs)})</h2>
<div class="tablewrap"><table><tr><th>Who</th><th>Says</th><th>Decide</th></tr>{rq or '<tr><td colspan=3 class=muted>No requests waiting.</td></tr>'}</table></div>
<h2 id="contributions" style="margin-top:28px">Contributions ({sum(1 for c in contribs if c['status'] == 'new')} new)</h2>
<p class="muted">Publish a memory to show it in "What the family remembers" on that person's page (following the close-family privacy rules), and mark it entered once recorded in tree.ged.</p>
<div class="tablewrap"><table><tr><th>From</th><th>About</th><th>What they shared</th><th></th></tr>{cb}</table></div>
<h2 style="margin-top:28px">Add someone directly</h2><form method="post" action="/admin/decide"><label for="addemail">Email</label><input id="addemail" name="email" type="email" required>
<label for="addname">Name</label><input name="name" id="addname">
<label for="pfilter">Filter tree list <span class=muted>(type a surname or ID to narrow the picker below)</span></label>
<input id="pfilter" type="search" placeholder="Filter people..." autocomplete="off">
<label for="addperson">Who are they in the tree? <span class=muted>(chosen from the name as you type; check it)</span></label><select name="person" id="addperson">{person_options()}</select>
<label for="addpw">Initial password <span class=muted>(optional, at least {MIN_PASSWORD_LEN} characters; leave blank to let them set their own)</span></label>
{_pw_input("addpw", "password", "new-password")}
<button name="decision" value="approved">Add and send welcome email</button></form>
<script>
(() => {{
  const t = s => (s || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().match(/[a-z]+/g) || [];
  const nm = document.getElementById("addname"), sel = document.getElementById("addperson"), pf = document.getElementById("pfilter");
  const allOpts = [...sel.options].map(o => ({{v: o.value, tx: o.text}}));
  if (pf) pf.addEventListener("input", () => {{
    const q = (pf.value || "").trim().toLowerCase(), cur = sel.value;
    sel.innerHTML = "";
    for (const item of allOpts) {{
      if (!q || !item.v || item.tx.toLowerCase().includes(q) || item.v === cur) {{
        const opt = document.createElement("option");
        opt.value = item.v; opt.text = item.tx;
        if (item.v === cur) opt.selected = true;
        sel.appendChild(opt);
      }}
    }}
  }});
  nm.addEventListener("input", () => {{
    const w = t(nm.value); if (w.length < 2) return;
    const hits = allOpts.filter(o => o.tx.includes("(living)") && (n => n.length > 1 && n[0] === w[0] && n[n.length - 1] === w[w.length - 1])(t(o.tx.split(" (")[0])));
    if (hits.length === 1) sel.value = hits[0].v;
  }});
}})();
</script>
<h2 style="margin-top:28px">Readers</h2><div class="tablewrap"><table><tr><th>Who</th><th>Status</th><th>Tree person</th><th>Last seen</th><th></th></tr>{rd}</table></div>
<p class="muted" style="margin-top:18px">{len(names)} living people in the build. <a href="/">Back to the site</a></p>""",
                wide=True, headers={"Cache-Control": "private, no-store"})


@app.post("/admin/relink")
def admin_relink(request: Request, email: str = Form(""), person: str = Form("")):
    if not admin_or_none(request) or not same_origin(request):
        return Response("Forbidden", 403)
    email = norm(email)
    pid = (person or "").strip().strip("@")
    if not valid_email(email) or (pid and not re.fullmatch(r"I\d+", pid)):
        return Response("Bad request", 400)
    with closing(db()) as con:
        con.execute("update readers set person = ? where email = ?", (pid or None, email))
        con.commit()
    return RedirectResponse("/admin", 303)


@app.post("/admin/decide")
def admin_decide(request: Request, email: str = Form(""), name: str = Form(""), decision: str = Form(""),
                 person: str = Form(""), password: str = Form("")):
    if not admin_or_none(request) or not same_origin(request):
        return Response("Forbidden", 403)
    email = norm(email)
    if decision not in ("approved", "denied") or not valid_email(email) or email == ADMIN_EMAIL:
        return Response("Bad request", 400)
    if decision == "denied":
        with closing(db()) as con:
            con.execute("delete from sessions where email = ?", (email,))
            con.execute("update links set expires = ? where email = ?", (0, email))
            con.commit()
    unsent = decide(email, name.strip() or None, decision, person, password=password)
    if unsent:
        return email_failed_page(email, unsent)
    return RedirectResponse("/admin", 303)


# ---------- local testing only: serve the static site behind the same check ----------

if SITE_DIR:
    @app.get("/{path:path}")
    def static(path: str, request: Request):
        if not reader_for(request):
            return RedirectResponse("/signin", 302)
        base = os.path.realpath(SITE_DIR)
        full = os.path.realpath(os.path.join(SITE_DIR, path or "index.html"))
        try:
            inside = os.path.commonpath([base, full]) == base
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(full):
            return Response(status_code=404)
        return FileResponse(full, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"})
