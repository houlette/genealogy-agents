#!/usr/bin/env python3
"""Zero-LLM Ancestry film range fetcher and numbered header/page contact-strip builder.

    # Fetch images 440..459 from Ancestry collection 8802 at >=15s intervals and build strips:
    BRIDGE_AGENT=worker-1 python3 tools/browser_bridge/recipes/ancestry_film_strip.py \
        --db 8802 --prefix 005544758_ --from-img 440 --to-img 459 --digits 5 \
        --out-dir scratch/worker-1/strips

    # Offline mode: build numbered contact strips from already-saved images:
    python3 tools/browser_bridge/recipes/ancestry_film_strip.py \
        --out-dir scratch/worker-1/strips --inputs scratch/worker-1/*.jpg

Builds numbered JPEG contact strips (default top 28% header band of each page, 10 bands
stacked vertically per strip) so a cheap vision screening model can scan 10 pages for
running headings, dates, or margin surnames in one call instead of 10 browser turns.
"""
import argparse
import json
import os
import sys
import time
from PIL import Image, ImageDraw

BRIDGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BRIDGE_DIR not in sys.path:
    sys.path.insert(0, BRIDGE_DIR)

import client  # noqa: E402

MIN_ANCESTRY_INTERVAL = 15.0


def build_contact_strips(image_items, out_dir, crop_rel=(0.0, 0.0, 1.0, 0.28),
                         per_strip=10, target_width=1400):
    """Build vertical contact strips from [(label, image_path), ...] and return manifest dict."""
    os.makedirs(out_dir, exist_ok=True)
    strips = []
    rl, rt, rr, rb = crop_rel
    for batch_idx in range(0, len(image_items), per_strip):
        batch = image_items[batch_idx:batch_idx + per_strip]
        panels = []
        for label, path in batch:
            with Image.open(path) as im:
                w, h = im.size
                box = (
                    max(0, int(rl * w)),
                    max(0, int(rt * h)),
                    min(w, max(1, int(rr * w))),
                    min(h, max(1, int(rb * h))),
                )
                sub = im.crop(box).convert("RGB")
                scale = target_width / float(max(1, sub.width))
                new_h = max(36, int(sub.height * scale))
                panel = sub.resize((target_width, new_h))
                draw = ImageDraw.Draw(panel)
                banner_w = min(target_width, max(160, 12 * len(label) + 24))
                draw.rectangle((0, 0, banner_w, 28), fill=(20, 20, 20))
                draw.text((8, 7), label, fill=(255, 255, 100))
                draw.line((0, new_h - 1, target_width, new_h - 1), fill=(200, 30, 30), width=2)
                panels.append((label, path, panel))

        total_h = sum(p.height for _, _, p in panels)
        canvas = Image.new("RGB", (target_width, max(1, total_h)), (255, 255, 255))
        y = 0
        rows_meta = []
        for label, path, p in panels:
            canvas.paste(p, (0, y))
            rows_meta.append({"label": label, "path": path, "y_top": y, "y_bottom": y + p.height})
            y += p.height
        strip_name = f"strip-{batch_idx // per_strip + 1:02d}.jpg"
        strip_path = os.path.join(out_dir, strip_name)
        canvas.save(strip_path, quality=85)
        strips.append({"strip": strip_path, "width": target_width, "height": total_h, "panels": rows_meta})

    manifest_path = os.path.join(out_dir, "manifest.json")
    manifest = {"crop_rel": list(crop_rel), "per_strip": per_strip, "strips": strips}
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def fetch_ancestry_range(db_id, prefix, from_img, to_img, digits, out_dir,
                         interval=MIN_ANCESTRY_INTERVAL, sleep_fn=time.sleep):
    """Claim ancestry, fetch each image via the media token API, and return [(label, path), ...]."""
    pace = max(MIN_ANCESTRY_INTERVAL, float(interval))
    raw_dir = os.path.join(out_dir, "pages")
    os.makedirs(raw_dir, exist_ok=True)
    first_iid = f"{prefix}{from_img:0{digits}d}"
    viewer_url = f"https://www.ancestry.com/imageviewer/collections/{db_id}/images/{first_iid}"
    page_id = client.claim("ancestry", viewer_url)
    fetched = []
    errors = []
    try:
        sleep_fn(4.0)
        for idx, num in enumerate(range(from_img, to_img + 1)):
            iid = f"{prefix}{num:0{digits}d}"
            dest = os.path.abspath(os.path.join(raw_dir, f"{iid}.jpg"))
            if os.path.exists(dest) and os.path.getsize(dest) > 1000:
                fetched.append((f"#{num:0{digits}d} ({iid})", dest))
                continue
            if idx > 0:
                sleep_fn(pace)
            js = (
                "async () => { "
                f"const r = await fetch('/imageviewer/api/media/token?dbId={db_id}&imageId={iid}', "
                "{credentials: 'include'}); "
                "if (!r.ok) return 'HTTP ' + r.status; "
                "const j = await r.json(); "
                "return j.imageDownloadUrl ? 'https://www.ancestry.com' + j.imageDownloadUrl : 'no imageDownloadUrl'; }"
            )
            dl_url = str(client.evaluate(page_id, js, timeout=30)).strip('"')
            if not dl_url.startswith("https://"):
                errors.append({"image": iid, "error": dl_url})
                if "429" in dl_url or "401" in dl_url or "403" in dl_url:
                    break
                continue
            client.download_file(page_id, dl_url, dest)
            if os.path.exists(dest):
                fetched.append((f"#{num:0{digits}d} ({iid})", dest))
    finally:
        try:
            client.release("ancestry")
        except Exception:
            pass
    return fetched, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", required=True, help="Directory under scratch/<agent>/ for pages and strips")
    ap.add_argument("--inputs", nargs="*", help="Offline mode: existing image paths to assemble into strips")
    ap.add_argument("--db", help="Ancestry collection dbId (e.g. 8802, 9061)")
    ap.add_argument("--prefix", default="", help="Image ID prefix before frame number, e.g. 005544758_")
    ap.add_argument("--from-img", type=int, help="Starting frame number")
    ap.add_argument("--to-img", type=int, help="Ending frame number (inclusive)")
    ap.add_argument("--digits", type=int, default=5, help="Zero-padded frame width (default: 5)")
    ap.add_argument("--interval", type=float, default=MIN_ANCESTRY_INTERVAL,
                    help=f"Seconds between fetches (enforced >= {MIN_ANCESTRY_INTERVAL:g}s)")
    ap.add_argument("--crop-rel", nargs=4, type=float, default=[0.0, 0.0, 1.0, 0.28],
                    metavar=("L", "T", "R", "B"), help="Relative crop box per page for the contact strip")
    ap.add_argument("--per-strip", type=int, default=10, help="Pages stacked per contact strip")
    args = ap.parse_args(argv)

    errors = []
    if args.inputs:
        items = [(os.path.basename(p), p) for p in args.inputs]
    else:
        if not (args.db and args.from_img is not None and args.to_img is not None):
            ap.error("pass either --inputs ... or (--db, --from-img, --to-img)")
        agent = os.environ.get("BRIDGE_AGENT")
        if not agent:
            sys.exit("ancestry_film_strip: set BRIDGE_AGENT before running live fetches")
        client.set_agent(agent)
        items, errors = fetch_ancestry_range(
            args.db, args.prefix, args.from_img, args.to_img,
            args.digits, args.out_dir, interval=args.interval,
        )

    manifest = build_contact_strips(
        items, args.out_dir, crop_rel=tuple(args.crop_rel), per_strip=args.per_strip,
    )
    manifest["errors"] = errors
    print(json.dumps({"strips": len(manifest["strips"]), "pages": len(items), "errors": errors}, indent=2))
    return 1 if errors and not items else 0


if __name__ == "__main__":
    sys.exit(main())
