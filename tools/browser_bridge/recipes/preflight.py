#!/usr/bin/env python3
"""Zero-LLM preflight check before dispatching browser retrieval workers.

    python3 tools/browser_bridge/recipes/preflight.py
    python3 tools/browser_bridge/recipes/preflight.py --site familysearch --site ancestry
    python3 tools/browser_bridge/recipes/preflight.py --url https://archives.orne.fr/

Checks:
  1. Bridge /ping responds with status=ok and version >= 2.
  2. Bridge /claims and /pages respond (Chrome DevTools connection approved, tab count sane).
  3. Requested --site claims are free (or held by BRIDGE_AGENT) and open tabs on those sites
     do not show obvious sign-out URLs (such as ident.familysearch.org).
  4. Optional --url external archive hosts answer an ASCII-encoded HTTP probe outside Chrome.

Exits 0 when ready, 1 when any check blocks work.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BRIDGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.dirname(BRIDGE_DIR)
for _d in (BRIDGE_DIR, TOOLS_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import client  # noqa: E402
import daemon  # noqa: E402

SIGNOUT_HINTS = {
    "familysearch": ("ident.familysearch.org", "/auth/", "signin"),
    "ancestry": ("/account/signin", "/signin"),
    "newspapers": ("/signin", "/account/signin"),
    "archion": ("/de/login", "/en/login"),
}


def ascii_url(url):
    return daemon._ascii_request_url(url)


def probe_external_url(url, timeout=10):
    """Return (ok, detail) for an external URL without opening a Chrome tab."""
    safe_url = ascii_url(url)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; genealogy-preflight/1.0)"}
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(safe_url, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return True, f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            # Any HTTP status below 500 proves the origin is reachable; 5xx means server outage.
            if e.code < 500:
                return True, f"HTTP {e.code}"
            if method == "HEAD" and e.code in (501, 405):
                continue
            return False, f"HTTP {e.code}"
        except Exception as e:
            last_err = str(e)
            if method == "HEAD":
                continue
            return False, last_err
    return False, "no HTTP answer"


def run_preflight(sites=(), urls=(), max_tabs=20, agent=None):
    """Run preflight checks and return dict with ok, checks, and warnings."""
    agent = agent or os.environ.get("BRIDGE_AGENT") or ""
    report = {"ok": True, "checks": [], "warnings": []}

    def fail(name, detail):
        report["ok"] = False
        report["checks"].append({"check": name, "ok": False, "detail": detail})

    def ok(name, detail):
        report["checks"].append({"check": name, "ok": True, "detail": detail})

    # 1. /ping
    try:
        req = urllib.request.Request(f"{client.URL}/ping")
        with urllib.request.urlopen(req, timeout=3) as resp:
            ping = json.loads(resp.read().decode("utf-8"))
        ver = int(ping.get("version", 0))
        if ping.get("status") != "ok":
            fail("ping", f"unexpected status: {ping}")
            return report
        if ver < 2:
            fail("ping", f"daemon version {ver} < 2 (site claims not enforced)")
            return report
        ok("ping", f"bridge up at {client.URL} (v{ver})")
    except Exception as e:
        fail("ping", f"bridge unreachable at {client.URL}: {e}")
        return report

    # 2. /claims and /pages
    try:
        claims_data = client.claims()
        pages = client.get_pages(mine=False)
        ok("chrome", f"{len(pages)} open tab(s), {len(claims_data.get('sites', {}))} active site claim(s)")
        if len(pages) > max_tabs:
            report["warnings"].append(
                f"{len(pages)} Chrome tabs open (over {max_tabs}); release spare tabs before batch runs"
            )
    except Exception as e:
        fail("chrome", f"Chrome DevTools not ready: {e}")
        return report

    # 3. Requested sites
    held_sites = claims_data.get("sites", {})
    for s in sites:
        norm = daemon.normalize_site(s) or s.lower()
        holder = (held_sites.get(norm) or held_sites.get(s.lower()) or {}).get("agent")
        if holder and holder != agent:
            fail(f"site:{norm}", f"currently claimed by {holder!r}; wait or pick another site")
            continue
        # Check open tabs on that site for obvious sign-out redirects.
        key = norm.split(".")[0]
        hints = SIGNOUT_HINTS.get(key, ())
        signed_out_urls = [
            p.get("url", "") for p in pages
            if norm in p.get("url", "").lower() and any(h in p.get("url", "").lower() for h in hints)
        ]
        if signed_out_urls:
            fail(f"site:{norm}", f"open tab looks signed out ({signed_out_urls[0][:100]})")
        else:
            ok(f"site:{norm}", f"available" + (f" (held by {holder})" if holder else ""))

    # 4. External URLs
    for u in urls:
        u_ok, detail = probe_external_url(u)
        if u_ok:
            ok(f"url:{u}", detail)
        else:
            fail(f"url:{u}", f"unreachable ({detail})")

    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", action="append", default=[], help="Site to check (e.g. familysearch, ancestry)")
    ap.add_argument("--url", action="append", default=[], help="External URL to probe via HTTP before opening Chrome")
    ap.add_argument("--max-tabs", type=int, default=20, help="Warn if open Chrome tabs exceed this count")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args(argv)

    rep = run_preflight(sites=args.site, urls=args.url, max_tabs=args.max_tabs)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        for item in rep["checks"]:
            tag = "OK  " if item["ok"] else "FAIL"
            print(f"[{tag}] {item['check']}: {item['detail']}")
        for w in rep["warnings"]:
            print(f"[WARN] {w}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
