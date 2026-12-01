"""AZ-CP-001 SOURCE-ONLY tests with synthetic images; no actual patient data."""
import hashlib
import io
import json
from pathlib import Path
import unittest
import zipfile

from PIL import Image, ImageFont

from clinical_presentations.engine import (
    Asset, CANVAS, HERE, LOGO_SHA256, build_internal_comparison,
)

REGULAR = "DejaVuSans.ttf"
BOLD = "DejaVuSans-Bold.ttf"


def synthetic_photo(left=(240, 40, 35), right=(38, 172, 65)):
    image = Image.new("RGB", (240, 320), left)
    image.paste(right, (120, 0, 240, 320))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def kwargs(**changes):
    data = {
        "case_code": "CASE_001", "doctor": "Учебный врач",
        "date_a": "2026-01-12", "date_b": "2026-11-12",
        "assets": [Asset("2026-01-12", "face_neutral", synthetic_photo(), "image/png"),
                   Asset("2026-11-12", "face_neutral", synthetic_photo(), "image/png")],
        "regular_font": REGULAR, "bold_font": BOLD,
        "test_font": True,
    }
    data.update(changes)
    return data


class ClinicalJPEGFoundationTests(unittest.TestCase):
    def test_exact_official_logo_source_sha256(self):
        raw = (HERE / "assets" / "logo-black-original.png").read_bytes()
        self.assertEqual(len(raw), 18271)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), LOGO_SHA256)
        with Image.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.size, (896, 1152))
            self.assertEqual(im.format, "PNG")

    def test_jpeg_and_zip_1920x1080_two_dates_same_slot(self):
        source_before = synthetic_photo()
        source_after = synthetic_photo(right=(90, 130, 200))
        assets = [Asset("2026-01-12", "face_neutral", source_before, "image/png"),
                  Asset("2026-11-12", "face_neutral", source_after, "image/png")]
        result = build_internal_comparison(**kwargs(assets=assets))
        self.assertEqual(len(result.slides), 1)
        name, jpg = result.slides[0]
        self.assertEqual(name, "01-face_neutral.jpg")
        with Image.open(io.BytesIO(jpg)) as slide:
            self.assertEqual(slide.format, "JPEG")
            self.assertEqual(slide.size, CANVAS)
        self.assertEqual(result.manifest["canvas"], [1920, 1080])
        self.assertEqual(result.manifest["dates"], ["2026-01-12", "2026-11-12"])
        self.assertEqual(result.manifest["scope"], "internal")
        self.assertEqual(result.manifest["slides"][0]["missing"], [])
        self.assertFalse(result.manifest["slides"][0]["alignment_confirmed"])
        self.assertEqual(result.manifest["slides"][0]["before_original_sha256"],
                         hashlib.sha256(source_before).hexdigest())
        self.assertEqual(result.manifest["slides"][0]["after_original_sha256"],
                         hashlib.sha256(source_after).hexdigest())
        with zipfile.ZipFile(io.BytesIO(result.zip_bytes)) as archive:
            self.assertEqual(archive.namelist(), [name, "manifest.json"])
            self.assertEqual(archive.read(name), jpg)
            self.assertEqual(json.loads(archive.read("manifest.json")), result.manifest)
        self.assertEqual(source_before, assets[0].original)
        self.assertEqual(source_after, assets[1].original)

    def test_reversed_and_same_date_cannot_reverse_before_after(self):
        for date_a, date_b in (
            ("2026-11-12", "2026-01-12"),
            ("2026-01-12", "2026-01-12"),
        ):
            with self.subTest(date_a=date_a, date_b=date_b):
                with self.assertRaisesRegex(ValueError, "строго раньше"):
                    build_internal_comparison(**kwargs(
                        date_a=date_a, date_b=date_b,
                    ))
        valid = build_internal_comparison(**kwargs())
        self.assertEqual(valid.manifest["dates"],
                         ["2026-01-12", "2026-11-12"])

    def test_missing_date_not_replaced_with_some_other_photo(self):
        only = Asset("2026-01-12", "face_neutral", synthetic_photo(), "image/png")
        unrelated = Asset("2026-11-12", "posture_back", synthetic_photo(), "image/png")
        result = build_internal_comparison(**kwargs(assets=[only, unrelated],
            slot_ids=["face_neutral", "posture_back"]))
        self.assertEqual(len(result.slides), 2)
        self.assertEqual(result.manifest["slides"][0]["missing"], ["2026-11-12"])
        self.assertEqual(result.manifest["slides"][1]["missing"], ["2026-01-12"])
        self.assertNotEqual(result.manifest["slides"][0]["before_original_sha256"], None)
        self.assertIsNone(result.manifest["slides"][0]["after_original_sha256"])
        self.assertIsNone(result.manifest["slides"][1]["before_original_sha256"])

    def test_manual_alignment_confirmation_is_not_forged(self):
        before = Asset("2026-01-12", "face_neutral", synthetic_photo(),
                       "image/png", alignment_confirmed=True)
        after = Asset("2026-11-12", "face_neutral", synthetic_photo(),
                      "image/png", alignment_confirmed=False)
        result = build_internal_comparison(**kwargs(assets=[before, after]))
        self.assertFalse(result.manifest["slides"][0]["alignment_confirmed"])
        verified = build_internal_comparison(**kwargs(assets=[
            before, Asset("2026-11-12", "face_neutral", synthetic_photo(),
                          "image/png", alignment_confirmed=True)]))
        self.assertTrue(verified.manifest["slides"][0]["alignment_confirmed"])

    def test_reject_unsafe_and_corrupt_assets(self):
        cases = [
            Asset("2026-01-12", "not_a_slot", synthetic_photo(), "image/png"),
            Asset("2026-01-12", "face_neutral", b"INVALID", "image/png"),
            Asset("2026-01-12", "face_neutral", synthetic_photo(), "image/jpeg"),
            Asset("2026-01-12", "face_neutral", synthetic_photo(), "image/svg+xml"),
        ]
        for asset in cases:
            with self.subTest(asset=asset):
                with self.assertRaises(ValueError):
                    build_internal_comparison(**kwargs(assets=[asset]))

    def test_exif_mirroring_is_blocked_before_render(self):
        image = Image.new("RGB", (64, 64), "white")
        exif = image.getexif()
        exif[274] = 2
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", exif=exif)
        with self.assertRaisesRegex(ValueError, "зеркального"):
            build_internal_comparison(**kwargs(assets=[
                Asset("2026-01-12", "face_profile_left", buffer.getvalue(), "image/jpeg")
            ]))

    def test_synthetic_photo_keeps_both_left_and_right_edges(self):
        result = build_internal_comparison(**kwargs())
        with Image.open(io.BytesIO(result.slides[0][1])) as slide:
            # Photo is contained, not cropped or mirrored. Checks color
            # identity at positions well inside the left and right halves.
            left = slide.getpixel((330, 600))
            right = slide.getpixel((610, 600))
        self.assertGreater(left[0], left[1] + 70)
        self.assertGreater(right[1], right[0] + 70)

    def test_no_overwrites_duplicated_stage_slot_or_invalid_dates(self):
        photo = synthetic_photo()
        with self.assertRaisesRegex(ValueError, "ревизии"):
            build_internal_comparison(**kwargs(assets=[
                Asset("2026-01-12", "face_neutral", photo, "image/png"),
                Asset("2026-01-12", "face_neutral", photo, "image/png")]))
        with self.assertRaises(ValueError):
            build_internal_comparison(**kwargs(date_a="2026-02-31"))
        with self.assertRaises(ValueError):
            build_internal_comparison(**kwargs(date_b="2026-01-12"))
        with self.assertRaises(ValueError):
            build_internal_comparison(**kwargs(case_code="../secret"))
        with self.assertRaises(ValueError):
            build_internal_comparison(**kwargs(slot_ids=["face_neutral", "face_neutral"]))

    def test_no_public_export_or_font_substitution(self):
        with self.assertRaises(PermissionError):
            build_internal_comparison(**kwargs(export_scope="public"))
        with self.assertRaisesRegex(ValueError, "Montserrat"):
            build_internal_comparison(**kwargs(test_font=False))

    def test_identical_input_gives_identical_jpeg_and_zip(self):
        a = build_internal_comparison(**kwargs())
        b = build_internal_comparison(**kwargs())
        self.assertEqual(a.slides, b.slides)
        self.assertEqual(a.zip_bytes, b.zip_bytes)
        self.assertEqual(a.manifest, b.manifest)

    def test_slot_map_is_seed_not_unverified_30_slide_claim(self):
        cfg = json.loads((HERE / "seed_protocol.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["status"], "SEED_ONLY_PENDING_SLOT_TO_SLIDE_MATCH")
        self.assertTrue(len(cfg["slots"]) >= 20)
        self.assertTrue(all(slot["slide_number"] is None for slot in cfg["slots"]))
        self.assertEqual(len({slot["id"] for slot in cfg["slots"]}), len(cfg["slots"]))


if __name__ == "__main__":
    unittest.main()
