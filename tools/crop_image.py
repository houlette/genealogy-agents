#!/usr/bin/env python3
"""Image crop utility for document records and certificates.

Usage:
    # Absolute pixel box (left, top, right, bottom):
    python3 tools/crop_image.py sources/input.jpg sources/output-crop.jpg --box 100 200 800 600

    # Relative coordinates (0.0 to 1.0):
    python3 tools/crop_image.py sources/input.jpg sources/output-crop.jpg --rel 0.1 0.2 0.8 0.6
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


def save_preview(src_im, box, preview_path, max_dim=1000):
    """Save a downscaled copy of src_im with a red rectangle showing box."""
    annotated = src_im.convert("RGB")
    draw = ImageDraw.Draw(annotated)
    width = max(3, max(annotated.size) // 400)
    draw.rectangle(box, outline=(220, 20, 20), width=width)
    if max(annotated.size) > max_dim:
        scale = max_dim / float(max(annotated.size))
        new_size = (max(1, int(annotated.width * scale)), max(1, int(annotated.height * scale)))
        annotated = annotated.resize(new_size)
    out = Path(preview_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    annotated.save(out, quality=85)
    return out


def main():
    parser = argparse.ArgumentParser(description="Crop an image file to extract records or signatures.")
    parser.add_argument("src", help="Path to input image")
    parser.add_argument("dst", help="Path to output cropped image")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                       help="Pixel coordinates (left top right bottom)")
    group.add_argument("--rel", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                       help="Relative fractions of image dimensions 0.0 to 1.0")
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
        if args.box:
            left, top, right, bottom = args.box
        else:
            r_l, r_t, r_r, r_b = args.rel
            left = int(r_l * w)
            top = int(r_t * h)
            right = int(r_r * w)
            bottom = int(r_b * h)

        # Bounds validation
        left = max(0, min(left, w - 1))
        top = max(0, min(top, h - 1))
        right = max(left + 1, min(right, w))
        bottom = max(top + 1, min(bottom, h))

        cropped = im.crop((left, top, right, bottom))
        dst_path = Path(args.dst)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(dst_path, quality=95)
        print(f"Saved crop: {dst_path} ({cropped.width}x{cropped.height} px, cropped from {w}x{h} px)")

        if args.preview:
            prev = save_preview(im, (left, top, right, bottom), args.preview)
            print(f"Saved preview: {prev}")

        if args.verify:
            problems, _longest, stddev = verify_crop(cropped, min_side=args.min_side, min_std=args.min_std)
            if problems:
                sys.stderr.write(f"Crop verification failed for {dst_path}: " + "; ".join(problems) + "\n")
                sys.exit(2)
            print(f"Verified crop: {cropped.width}x{cropped.height} px, ink stddev={stddev:.1f} (OK)")

if __name__ == "__main__":
    main()
