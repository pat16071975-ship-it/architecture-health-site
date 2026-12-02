"""Synthetic product review of the actual protected presentation renderer.

No patient information. All 64 reference positions are filled with artificial
geometric cards. The output is for visual review only, not a medical case.
"""
from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import protected_30slide as renderer
from .template_geometry import load_reference_geometry


def synthetic_frame(slide, shape, rect, revision):
    # Match the source frame aspect ratio; no real face/body/diagnostic data.
    ratio = rect.width / rect.height
    width, height = (800, max(120, round(800 / ratio))) if ratio >= 1 else (
        max(120, round(800 * ratio)), 800)
    im = Image.new("RGB", (width, height), "#e8f1f5")
    draw = ImageDraw.Draw(im)
    palette = ("#2875a1", "#36778a", "#52678f", "#547c70")
    color = palette[(slide + shape) % len(palette)]
    for y in range(0, height, max(20, height // 12)):
        draw.line((0, y, width, y), fill="#cfdee5", width=1)
    for x in range(0, width, max(20, width // 12)):
        draw.line((x, 0, x, height), fill="#cfdee5", width=1)
    pad = max(6, min(width, height) // 15)
    draw.rounded_rectangle((pad, pad, width-pad-1, height-pad-1),
                           radius=pad, outline=color, width=3)
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(11, min(32, width//15)))
    if rect.kind == "t":
        label = "TEST " + str(shape)
        draw.text((pad+4, max(pad, height//2-15)), label, fill=color, font=font)
    else:
        # Abstract reference marker with identical proportions in both dates.
        radius = max(10, min(width, height)//7)
        cx, cy = width//2, height//2 - radius
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill=color)
        draw.line((cx, cy+radius, cx, min(height-pad-10, cy+4*radius)), fill=color,
                  width=max(4, radius//4))
        draw.line((pad, cy, width-pad, cy), fill="#a89648", width=2)
        draw.text((pad+4, pad+3), f"{slide:02d}/{shape:02d}", fill=color, font=font)
        draw.text((pad+4, height-pad-font.size-4), "TEST", fill=color, font=font)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    dates = ("2026-01-15", "2026-11-15")
    assets = {}
    geometry = load_reference_geometry()
    for slide, shapes in enumerate(geometry, 1):
        for shape, rect in enumerate(shapes, 1):
            for d, date in enumerate(dates):
                payload = synthetic_frame(slide, shape, rect, d)
                assets[date, slide, shape] = {
                    "bytes": payload, "mime": "image/png",
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "revision": 1, "kind": rect.kind,
                }
    common = dict(photos=assets, regular_font="DejaVuSans.ttf",
                  bold_font="DejaVuSans-Bold.ttf", test_font=True)
    result = renderer.build_single_date_slides(stage_date=dates[0], **common)
    comparison = renderer.build_30_slides(before=dates[0], after=dates[1], **common)
    for label, item in (("first-examination", result), ("comparison", comparison)):
        assert len(item.slides) == 30
        assert sum(len(row["sources"]) for row in item.manifest["slides"]) == (64 if label == "first-examination" else 128)
        (args.output / f"{label}-30-JPEG.zip").write_bytes(item.zip_bytes)
        # 6 x 5 actual JPEG thumbnails, with ample readable slide numbering.
        sheet = Image.new("RGB", (1800, 900), "#e8edf0")
        for idx, (name, raw) in enumerate(item.slides):
            with Image.open(io.BytesIO(raw)) as im:
                assert im.size == (1920, 1080) and im.format == "JPEG"
                thumb = ImageOps.contain(im, (292, 165), Image.Resampling.LANCZOS)
                sheet.paste(thumb, (idx%6*300+4, idx//6*180+4))
        sheet.save(args.output / f"{label}-all-30.jpg", "JPEG", quality=93)
        for slide in (1, 2, 3, 6, 9, 14, 30):
            (args.output / f"{label}-{slide:02d}.jpg").write_bytes(item.slides[slide-1][1])
    print("PROTECTED_PRODUCT_RENDER=PASS; FIRST_DATE=30; COMPARISON=30; CELLS=64; PATIENT_DATA=NONE")


if __name__ == "__main__":
    main()
