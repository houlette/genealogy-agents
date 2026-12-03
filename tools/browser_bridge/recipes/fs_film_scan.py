#!/usr/bin/env python3
"""Zero-LLM FamilySearch DGS film range scanner with anti-throttle pacing and SHA-256 checks.

    BRIDGE_AGENT=worker-1 python3 tools/browser_bridge/recipes/fs_film_scan.py \
        --url "https://www.familysearch.org/ark:/61903/3:1:3Q9M-CSW2-T7QT-3?view=explore&grid=off" \
        --from-img 100 --to-img 130 --out-dir scratch/worker-1/scan --match "Trexler|Traxler"

Steps through a FamilySearch viewer image range at >= 20 second intervals, clears the
browser's resource-timing buffer periodically, writes one JSONL record per image to
<out-dir>/ocr.jsonl, halts immediately on rate-limit or sign-out banners (exit 2), and
optionally saves matching images via client.download_fs while verifying each downloaded
image has a distinct SHA-256 (catching stale viewer buffers).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

BRIDGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BRIDGE_DIR not in sys.path:
    sys.path.insert(0, BRIDGE_DIR)

import client  # noqa: E402

MIN_INTERVAL_SEC = 20.0
BLOCK_PATTERNS = (
    "pardon our interruption",
    "unusual activity",
    "ident.familysearch.org",
    "not currently digitally accessible",
    "too many requests",
)

STEP_TO_IMAGE_JS = """(imgNum) => {
    const input = document.querySelector('input[aria-label="Enter Image number"]');
    if (!input) return {ok: false, error: 'FamilySearch image-number control not found', url: location.href};
    input.focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, String(imgNum));
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
    return {ok: true, url: location.href};
}"""

READ_VIEWER_JS = """() => {
    if (typeof performance !== 'undefined' && performance.clearResourceTimings) {
        performance.clearResourceTimings();
    }
    const text = (document.body && document.body.innerText) ? document.body.innerText : '';
    const input = document.querySelector('input[aria-label="Enter Image number"]');
    return {
        url: location.href,
        title: document.title || '',
        shown_image: input ? input.value : '',
        text: text.slice(0, 16000)
    };
}"""


def is_blocked_state(url, text):
    blob = f"{url}\n{text}".lower()
    for pat in BLOCK_PATTERNS:
        if pat in blob:
            return pat
    return None


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_grid_off(url):
    if "grid=on" in url:
        return url.replace("grid=on", "grid=off")
    if "ark:/61903/3:1:" in url and "grid=" not in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}view=explore&grid=off"
    return url


def scan_range(url, from_img, to_img, out_dir, match_re=None, interval=MIN_INTERVAL_SEC,
               download_prefix=None, sleep_fn=time.sleep):
    """Step through [from_img, to_img] and write <out_dir>/ocr.jsonl. Returns summary dict."""
    pace = max(MIN_INTERVAL_SEC, float(interval))
    os.makedirs(out_dir, exist_ok=True)
    jsonl_path = os.path.join(out_dir, "ocr.jsonl")
    seen_hashes = {}
    hits = []
    scanned = 0
    halted = None

    start_url = ensure_grid_off(url)
    page_id = client.claim("familysearch", start_url)
    try:
        sleep_fn(4.0)
        with open(jsonl_path, "a", encoding="utf-8") as log_f:
            for idx, img_num in enumerate(range(from_img, to_img + 1)):
                if idx > 0:
                    sleep_fn(pace)
                step_res = client.evaluate(page_id, f"({STEP_TO_IMAGE_JS})({int(img_num)})")
                if not isinstance(step_res, dict) or not step_res.get("ok"):
                    halted = f"viewer control missing at image {img_num}: {step_res}"
                    break
                sleep_fn(3.5)
                state = client.evaluate(page_id, READ_VIEWER_JS)
                if not isinstance(state, dict):
                    halted = f"unexpected viewer state at image {img_num}: {state}"
                    break
                block_reason = is_blocked_state(state.get("url", ""), state.get("text", ""))
                if block_reason:
                    halted = f"blocked ({block_reason}) at image {img_num}"
                    break
                scanned += 1
                text = state.get("text", "")
                matched = bool(match_re.search(text)) if match_re else False
                rec = {
                    "image": img_num,
                    "shown_image": state.get("shown_image", ""),
                    "url": state.get("url", ""),
                    "matched": matched,
                    "text": text,
                }
                if matched:
                    hits.append(img_num)
                    if download_prefix:
                        dest_name = f"{download_prefix}-img{img_num:04d}.jpg"
                        dl = client.download_fs(img_num, dest_name, page=page_id, allow_button=False)
                        saved_path = dl.get("path") if isinstance(dl, dict) else None
                        if saved_path and os.path.exists(saved_path):
                            digest = file_sha256(saved_path)
                            if digest in seen_hashes:
                                os.remove(saved_path)
                                halted = (f"duplicate SHA-256 on image {img_num} "
                                          f"(matches image {seen_hashes[digest]}; stale viewer buffer)")
                                log_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                log_f.flush()
                                break
                            seen_hashes[digest] = img_num
                            rec["saved"] = saved_path
                            rec["sha256"] = digest
                log_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                log_f.flush()
    finally:
        try:
            client.release("familysearch")
        except Exception:
            pass

    return {
        "scanned": scanned,
        "from_img": from_img,
        "to_img": to_img,
        "hits": hits,
        "halted": halted,
        "jsonl": jsonl_path,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True, help="Starting FamilySearch film viewer ARK URL")
    ap.add_argument("--from-img", type=int, required=True)
    ap.add_argument("--to-img", type=int, required=True)
    ap.add_argument("--out-dir", required=True, help="Output directory under scratch/<agent>/")
    ap.add_argument("--match", help="Optional regex to flag matching OCR/index text")
    ap.add_argument("--interval", type=float, default=MIN_INTERVAL_SEC,
                    help=f"Seconds between images (enforced >= {MIN_INTERVAL_SEC:g}s)")
    ap.add_argument("--download-prefix", help="If set, save matching images into sources/<prefix>-imgNNNN.jpg")
    args = ap.parse_args(argv)

    agent = os.environ.get("BRIDGE_AGENT")
    if not agent:
        sys.exit("fs_film_scan: set BRIDGE_AGENT before running")
    client.set_agent(agent)
    regex = re.compile(args.match, re.I) if args.match else None
    summary = scan_range(
        args.url, args.from_img, args.to_img, args.out_dir,
        match_re=regex, interval=args.interval, download_prefix=args.download_prefix,
    )
    print(json.dumps(summary, indent=2))
    return 2 if summary["halted"] else 0


if __name__ == "__main__":
    sys.exit(main())
