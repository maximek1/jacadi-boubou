"""Convert product images from square to 4:5 portrait.

Rule (decided from geometry, no ML):
  - Garment touches both top and bottom of the frame
      -> crop the sides to 4:5 (1120x1400 for a 1400px square),
         window centered on the content bbox (cuts the least possible).
  - Otherwise
      -> expand to 1400x1750, padding white on the side(s) that have margin:
         touches bottom -> pad up, touches top -> pad down, neither -> both.

Usage:
  python resize_4_5.py [--src input] [--out images-processed] [--dry-run]
                       [--threshold 235] [--touch 10]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

TOUCH = 10  # margin in px below which the content counts as "touching" the edge


def is_textured(img: Image.Image, threshold: int) -> bool:
    """True when the border background is non-uniform (lifestyle shots
    on snow, fabric, etc.): a flat fill would visibly seam, so the
    right transform is crop, never pad."""
    a = np.asarray(img)
    border = np.concatenate([
        a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3),
        a[:, :4].reshape(-1, 3), a[:, -4:].reshape(-1, 3),
    ])
    light = border[border.mean(axis=1) >= threshold]
    if len(light) < 256:
        return True  # no uniform background to sample -> don't pad
    luma = light.mean(axis=1)
    return float(np.percentile(luma, 90) - np.percentile(luma, 10)) >= 4.0


def classify_image(img: Image.Image, threshold: int, touch: int):
    """Full-image classification: textured backgrounds force crop."""
    gray = np.asarray(img.convert("L")).astype(np.int16)
    mask = gray < threshold
    if is_textured(img, threshold):
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return "empty", None
        return "crop", (int(xs.min()), int(xs.max()),
                        int(ys.min()), int(ys.max()))
    return classify(mask, touch)


def classify(mask: np.ndarray, touch: int):
    """Return (mode, detail) from a content mask (True = garment)."""
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return "empty", None
    h, w = mask.shape
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    touches_top, touches_bot = y0 <= touch, (h - 1 - y1) <= touch
    if touches_top and touches_bot:
        return "crop", (x0, x1, y0, y1)
    if touches_top and not touches_bot:
        return "pad-down", (x0, x1, y0, y1)
    if not touches_top and touches_bot:
        return "pad-up", (x0, x1, y0, y1)
    return "pad-both", (x0, x1, y0, y1)


def crop_window(x0: int, x1: int, width: int, target_w: int, colsum=None):
    """4:5 window keeping the most content; falls back to bbox-centered."""
    if colsum is not None and width > target_w and len(colsum) == width:
        csum = np.concatenate([[0], np.cumsum(colsum)])
        scores = csum[target_w:] - csum[:-target_w]
        left = int(np.argmax(scores))
        return left, left + target_w
    cx = (x0 + x1) // 2
    left = min(max(cx - target_w // 2, 0), width - target_w)
    return left, left + target_w


def background_color(img: Image.Image, threshold: int):
    """Median color of background border pixels (light ones only).

    Garment may cover some edges, so every border pixel darker than
    `threshold` is excluded; falls back to the full border if none qualify.
    """
    a = np.asarray(img)
    border = np.concatenate([
        a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3),
        a[:, :4].reshape(-1, 3), a[:, -4:].reshape(-1, 3),
    ])
    bg = border[border.mean(axis=1) >= threshold]
    if len(bg) == 0:
        bg = border
    return tuple(int(v) for v in np.median(bg, axis=0))


def process(img: Image.Image, mode: str, bbox, threshold: int):
    w, h = img.size
    if w * 5 == h * 4:
        return img, "already 4:5"
    if mode.startswith("pad") and w * 5 < h * 4 or mode == "crop":
        # crop branch: too wide for 4:5 (or explicitly cropping)
        target_w = round(h * 4 / 5)
        if mode == "crop" and bbox:
            gray = np.asarray(img.convert("L")).astype(np.int16)
            colsum = (gray < threshold).sum(axis=0)
            left, right = crop_window(bbox[0], bbox[1], w, target_w, colsum)
        else:  # centered
            left = (w - target_w) // 2
            right = left + target_w
        return img.crop((left, 0, right, h)), f"cropped to {target_w}x{h}"
    # too narrow -> pad white vertically
    target_h = round(w * 5 / 4)
    extra = target_h - h
    pad_top, pad_bot = {
        "pad-up": (extra, 0),
        "pad-down": (0, extra),
        "pad-both": (extra // 2, extra - extra // 2),
    }[mode]
    canvas = Image.new("RGB", (w, target_h), background_color(img, threshold))
    canvas.paste(img, (0, pad_top))
    return canvas, f"padded {pad_top} up / {pad_bot} down -> {w}x{target_h}"


def clear_dir(out: Path, dry_run: bool):
    if not dry_run and out.exists():
        for f in out.iterdir():
            if f.is_file() or f.is_symlink():
                f.unlink()
        print(f"cleared {out}")


def process_folder(src: Path, out: Path, args) -> int:
    """Process one source folder; return number of failures."""
    clear_dir(out, args.dry_run)
    exts = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
    files = sorted(p for p in src.rglob("*") if p.suffix.lower() in exts)
    if not files:
        print(f"no images under {src}")
        return 1

    failures = 0
    for p in files:
        img = Image.open(p).convert("RGB")
        mode, bbox = classify_image(img, args.threshold, args.touch)
        if mode == "empty":
            print(f"{p}: EMPTY (no content found) - skipped")
            failures += 1
            continue
        result, detail = process(img, mode, bbox, args.threshold)
        print(f"{p}: {mode:8s} {img.size} -> {result.size}  [{detail}]")
        if not args.dry_run:
            dest = (out / p.stem).with_suffix(".jpg")
            dest.parent.mkdir(parents=True, exist_ok=True)
            result.save(dest, quality=95, subsampling=0)
            print(f"  -> {dest}")
    return failures


def main():
    if getattr(sys, "frozen", False):
        here = Path(sys.executable).resolve().parent
    else:
        here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="Resize product images from square to 4:5. "
                    "Folders given positionally are each processed "
                    "(e.g. drag-and-drop onto the app icon).")
    ap.add_argument("folders", nargs="*",
                    help="folders to process; output lands in a sibling "
                         "'<name>-processed' folder")
    ap.add_argument("--src", help=f"source folder (default: {here / 'input'})")
    ap.add_argument("--out", help=f"output folder (default: {here / 'images-processed'})")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--threshold", type=int, default=235,
                    help="gray value below which a pixel counts as content")
    ap.add_argument("--touch", type=int, default=TOUCH)
    args = ap.parse_args()

    if args.folders:
        jobs = [(Path(f), Path(f).parent / (Path(f).name + "-processed"))
                for f in args.folders]
    else:
        src = Path(args.src) if args.src else (here / "input" if (here / "input").exists() else Path("input"))
        out = Path(args.out) if args.out else (here / "images-processed" if src == here / "input" else src.parent / "images-processed")
        jobs = [(src, out)]

    failures = sum(process_folder(src, out, args) for src, out in jobs)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
