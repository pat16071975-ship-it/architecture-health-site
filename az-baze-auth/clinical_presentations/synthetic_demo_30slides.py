"""Offline synthetic-only preview for AZ-CP-004. Never reads actual case data."""
from __future__ import annotations

import argparse
import io
from pathlib import Path

from PIL import Image, ImageDraw

from .draft_30slide_renderer import DraftCellAsset, build_draft_30slide_comparison


def _demo_picture(code: int, date_number: int) -> bytes:
    # High-contrast synthetic markers; not anatomical or patient images.
    tint = ((37 * code + 45 * date_number) % 190 + 50,
            (71 * code + 24 * date_number) % 190 + 50,
            (13 * code + 95 * date_number) % 190 + 50)
    picture = Image.new("RGB", (320, 420), tint)
    paint = ImageDraw.Draw(picture)
    for i in range(0, 320, 40):
        paint.line((i, 0, i, 420), fill=(245, 245, 245), width=2)
    for j in range(0, 420, 40):
        paint.line((0, j, 320, j), fill=(245, 245, 245), width=2)
    paint.rectangle((45, 80, 275, 335), outline=(0, 0, 0), width=8)
    paint.text((55, 180), "SYNTHETIC", fill=(0, 0, 0))
    blob = io.BytesIO()
    picture.save(blob, format="PNG")
    return blob.getvalue()


def generate_demo(output_dir: Path):
    date_a, date_b = "2026-01-01", "2026-10-01"
    assets = []
    # A full six-cell occlusion source layout, several face/posture cells,
    # diagnostic slides, and explicitly confirmed video still placeholders.
    for slide, shapes in ((2, (1, 2, 3, 4)),
                          (3, (1, 2, 3)),
                          (6, (1, 2, 3, 4, 5, 6)),
                          (7, (1, 2)),
                          (14, (1, 2)),
                          (16, (1,)),
                          (30, (1,))):
        for shape in shapes:
            for i, stage_date in enumerate((date_a, date_b)):
                assets.append(DraftCellAsset(
                    stage_date=stage_date, slide_number=slide,
                    shape_index=shape, source_kind="p",
                    original=_demo_picture(slide * 10 + shape, i),
                    mime_type="image/png", synthetic_source=True,
                ))
    for stage_date, i in ((date_a, 0), (date_b, 1)):
        assets.append(DraftCellAsset(
            stage_date=stage_date, slide_number=8, shape_index=1,
            source_kind="m", original=_demo_picture(80, i),
            mime_type="image/png", clinician_confirmed_still=True,
            source_video_id="synthetic_motion_1", synthetic_source=True,
        ))
    result = build_draft_30slide_comparison(
        date_a=date_a, date_b=date_b, assets=assets,
        regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
        test_font=True, preview_is_synthetic=True,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "az-cp004-synthetic-30-slides.zip"
    archive_path.write_bytes(result.zip_bytes)
    return archive_path


def main():
    parser = argparse.ArgumentParser(description="Synthetic AZ-CP-004 layout demo only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    generated = generate_demo(args.output)
    print("SYNTHETIC_30_SLIDES_CREATED=" + generated.name)


if __name__ == "__main__":
    main()
