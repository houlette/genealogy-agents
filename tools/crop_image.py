#!/usr/bin/env python3
"""Image crop utility for document records and certificates.

Usage:
    # Absolute pixel box (left, top, right, bottom):
    python3 tools/crop_image.py sources/input.jpg sources/output-crop.jpg --box 100 200 800 600

    # Relative coordinates (0.0 to 1.0):
    python3 tools/crop_image.py sources/input.jpg sources/output-crop.jpg --rel 0.1 0.2 0.8 0.6

    # Tabular register / census row with stitched page column/year header strip:
    python3 tools/crop_image.py sources/page.jpg sources/row-crop.jpg --rel 0.02 0.72 0.98 0.84 --header-rel 0.02 0.04 0.98 0.14
"""
import argparse
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageStat


def crop_stats(im):
    """Return (longest_side, grayscale_stddev) for a PIL Image."""
    gray = im.convert("L")
    stat = ImageStat.Stat(gray)
    stddev = stat.stddev[0] if stat.stddev else 0.0
    if math.isnan(stddev):
        stddev = 0.0
    return max(im.width, im.height), stddev


def verify_crop(im, min_side=700, min_std=4.0):
    """Return list of quality problems with a cropped document image."""
    longest, stddev = crop_stats(im)
    problems = []
    if longest < min_side:
        problems.append(f"longest side is {longest} px (under {min_side} px minimum for readable handwriting)")
    if stddev < min_std:
        problems.append(f"pixel contrast stddev is {stddev:.1f} (under {min_std:.1f}; crop looks blank or solid margin)")
    return problems, longest, stddev


def save_preview(src_im, box, preview_path, max_dim=1000, header_box=None):
    """Save a downscaled copy of src_im with red rectangle showing box (and blue for header_box)."""
    annotated = src_im.convert("RGB")
    draw = ImageDraw.Draw(annotated)
    width = max(3, max(annotated.size) // 400)
    if header_box:
        draw.rectangle(header_box, outline=(30, 90, 220), width=width)
    draw.rectangle(box, outline=(220, 20, 20), width=width)
    if max(annotated.size) > max_dim:
        scale = max_dim / float(max(annotated.size))
        new_size = (max(1, int(annotated.width * scale)), max(1, int(annotated.height * scale)))
        annotated = annotated.resize(new_size)
    out = Path(preview_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    annotated.save(out, quality=85)
    return out


def _clamp_box(raw_box, is_rel, w, h):
    if is_rel:
        r_l, r_t, r_r, r_b = raw_box
        left, top, right, bottom = int(r_l * w), int(r_t * h), int(r_r * w), int(r_b * h)
    else:
        left, top, right, bottom = raw_box
    left = max(0, min(left, w - 1))
    top = max(0, min(top, h - 1))
    right = max(left + 1, min(right, w))
    bottom = max(top + 1, min(bottom, h))
    return (left, top, right, bottom)


def stitch_header(header_im, entry_im, divider_px=3):
    """Stack header_im above entry_im with a thin dark divider rule, matching widths."""
    target_w = max(header_im.width, entry_im.width)
    if header_im.width != target_w:
        new_h = max(1, int(round(header_im.height * (target_w / float(header_im.width)))))
        header_im = header_im.resize((target_w, new_h))
    if entry_im.width != target_w:
        new_h = max(1, int(round(entry_im.height * (target_w / float(entry_im.width)))))
        entry_im = entry_im.resize((target_w, new_h))
    mode = "RGB" if (header_im.mode != entry_im.mode or header_im.mode not in ("RGB", "L")) else header_im.mode
    h_conv = header_im.convert(mode)
    e_conv = entry_im.convert(mode)
    div_color = 80 if mode == "L" else (80, 80, 80)
    total_h = h_conv.height + divider_px + e_conv.height
    combined = Image.new(mode, (target_w, total_h), div_color)
    combined.paste(h_conv, (0, 0))
    combined.paste(e_conv, (0, h_conv.height + divider_px))
    return combined


def main():
    parser = argparse.ArgumentParser(description="Crop an image file to extract records or signatures.")
    parser.add_argument("src", help="Path to input image")
    parser.add_argument("dst", help="Path to output cropped image")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                       help="Pixel coordinates (left top right bottom)")
    group.add_argument("--rel", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                       help="Relative fractions of image dimensions 0.0 to 1.0")
    hgroup = parser.add_mutually_exclusive_group(required=False)
    hgroup.add_argument("--header-box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Optional pixel box for page column/year header to stitch above the entry crop")
    hgroup.add_argument("--header-rel", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Optional relative 0.0..1.0 box for page column/year header to stitch above the entry crop")
    parser.add_argument("--verify", action="store_true",
                        help="Fail (exit 2) if crop longest side < --min-side or crop has near-zero ink contrast")
    parser.add_argument("--min-side", type=int, default=700,
                        help="Minimum longest side in pixels when --verify is set (default: 700)")
    parser.add_argument("--min-std", type=float, default=4.0,
                        help="Minimum grayscale stddev when --verify is set (default: 4.0)")
    parser.add_argument("--preview", metavar="PATH",
                        help="Optional path to save a downscaled full-page thumbnail with the crop outlined in red")

    args = parser.parse_args()

    src_path = Path(args.src)
    if not src_path.exists():
        sys.exit(f"Error: Source image not found: {src_path}")

    with Image.open(src_path) as im:
        w, h = im.size
        entry_box = _clamp_box(args.box if args.box else args.rel, bool(args.rel), w, h)
        cropped = im.crop(entry_box)
        hdr_box = None
        if args.header_box or args.header_rel:
            hdr_box = _clamp_box(args.header_box if args.header_box else args.header_rel, bool(args.header_rel), w, h)
            hdr_crop = im.crop(hdr_box)
            cropped = stitch_header(hdr_crop, cropped)
        dst_path = Path(args.dst)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(dst_path, quality=95)
        hdr_note = " with header strip" if hdr_box else ""
        print(f"Saved crop{hdr_note}: {dst_path} ({cropped.width}x{cropped.height} px, cropped from {w}x{h} px)")

        if args.preview:
            prev = save_preview(im, entry_box, args.preview, header_box=hdr_box)
            print(f"Saved preview: {prev}")

        if args.verify:
            problems, _longest, stddev = verify_crop(cropped, min_side=args.min_side, min_std=args.min_std)
            if problems:
                sys.stderr.write(f"Crop verification failed for {dst_path}: " + "; ".join(problems) + "\n")
                sys.exit(2)
            print(f"Verified crop: {cropped.width}x{cropped.height} px, ink stddev={stddev:.1f} (OK)")

if __name__ == "__main__":
    main()
