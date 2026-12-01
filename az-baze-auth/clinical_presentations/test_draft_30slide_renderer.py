"""Synthetic, source-only AZ-CP-004 regressions. Never use clinical media."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image

from clinical_presentations.draft_30slide_renderer import (
    DraftCellAsset, build_draft_30slide_comparison, _reference_map,
    _scaled_cell, PANEL_X,
)
from clinical_presentations.template_geometry import load_reference_geometry


def synthetic_photo(color):
    sample = Image.new("RGB", (120, 120), color)
    target = io.BytesIO()
    sample.save(target, format="PNG")
    return target.getvalue()


class DraftThirtySlideRendererTests(unittest.TestCase):
    before = "2026-01-01"
    after = "2026-10-01"

    def render(self, assets=(), **override):
        arguments = dict(
            date_a=self.before, date_b=self.after, assets=list(assets),
            regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
            preview_is_synthetic=True, test_font=True,
        )
        arguments.update(override)
        return build_draft_30slide_comparison(**arguments)

    def item(self, slide, shape, kind="p", date=None, color="red", **kw):
        return DraftCellAsset(
            stage_date=date or self.before, slide_number=slide,
            shape_index=shape, source_kind=kind, original=synthetic_photo(color),
            mime_type="image/png", synthetic_source=True, **kw,
        )

    def test_exactly_thirty_jpegs_from_original_64_source_shape_geometry(self):
        result = self.render()
        self.assertEqual(len(result.slides), 30)
        self.assertEqual(len(result.manifest["slides"]), 30)
        self.assertEqual(result.manifest["status"], "SOURCE_ONLY_SYNTHETIC_DRAFT")
        self.assertFalse(result.manifest["rendering_enabled_in_AZ_BAZE"])
        self.assertFalse(result.manifest["clinical_cell_bindings_approved"])
        self.assertFalse(result.manifest["two_date_layout_approved"])
        with zipfile.ZipFile(io.BytesIO(result.zip_bytes)) as archive:
            self.assertEqual(len(archive.namelist()), 31)
            self.assertEqual(archive.namelist()[-1], "manifest.json")
            self.assertEqual(json.loads(archive.read("manifest.json")), result.manifest)
            for i, (name, jpeg) in enumerate(result.slides, 1):
                self.assertEqual(name, f"{i:02d}-draft.jpg")
                self.assertEqual(hashlib.sha256(jpeg).hexdigest(),
                                 result.manifest["slides"][i-1]["jpeg_sha256"])
                with Image.open(io.BytesIO(jpeg)) as image:
                    self.assertEqual(image.format, "JPEG")
                    self.assertEqual(image.size, (1920, 1080))
        self.assertEqual(sum(r["source_shape_count"] for r in result.manifest["slides"]), 64)
        self.assertEqual(sum(r["explicit_synthetic_inputs"] for r in result.manifest["slides"]), 0)

    def test_source_geometry_explicit_same_shape_two_dates_no_guessing(self):
        before=self.item(2, 1, date=self.before, color="red")
        after=self.item(2, 1, date=self.after, color="blue")
        output=self.render([before,after])
        row=output.manifest["slides"][1]
        self.assertEqual(row["explicit_synthetic_inputs"], 2)
        self.assertEqual(row["missing_by_date"][0]["shape_indices"], [2,3,4])
        self.assertEqual(row["missing_by_date"][1]["shape_indices"], [2,3,4])
        with Image.open(io.BytesIO(output.slides[1][1])) as im:
            original=load_reference_geometry()[1][0]
            for panel_index, major in ((0,"red"),(1,"blue")):
                x,y,w,h = _scaled_cell([original.x,original.y,original.width,
                                         original.height], PANEL_X[panel_index])
                point=im.getpixel((x+w//2,y+h//2))
                self.assertGreater(point[0 if major=="red" else 2], 180)
                self.assertLess(point[2 if major=="red" else 0], 95)
        # The source PPTX shape_index=2 is rightmost, not the second X position.
        geometry=load_reference_geometry()[1]
        self.assertNotEqual([s.x for s in geometry], sorted(s.x for s in geometry))

    def test_video_still_requires_explicit_confirmation_and_opaque_video_id(self):
        still = self.item(8, 1, kind="m")
        with self.assertRaises(PermissionError):
            self.render([still])
        with self.assertRaises(PermissionError):
            self.render([replace(still, clinician_confirmed_still=True)])
        approved = replace(still, clinician_confirmed_still=True,
                           source_video_id="synthetic_motion_1")
        result = self.render([approved])
        self.assertEqual(result.manifest["slides"][7]["video_stills_confirmed"], 1)
        self.assertEqual(result.manifest["slides"][7]["explicit_synthetic_inputs"], 1)
        self.assertNotIn("synthetic_motion_1", json.dumps(result.manifest))

    def test_six_cell_occlusion_grid_and_cross_date_missing_slots(self):
        # Original slide 6 contains six independent picture rectangles.
        original = load_reference_geometry()[5]
        self.assertEqual(len(original), 6)
        self.assertTrue(all(shape.kind == "p" for shape in original))
        a = [self.item(6, i, color="red") for i in range(1, 7)]
        b = [self.item(6, 2, date=self.after, color="blue"),
             self.item(6, 5, date=self.after, color="green")]
        rendered = self.render(a + b)
        row = rendered.manifest["slides"][5]
        self.assertEqual(row["source_shape_count"], 6)
        self.assertEqual(row["explicit_synthetic_inputs"], 8)
        self.assertEqual(row["missing_by_date"][0]["shape_indices"], [])
        self.assertEqual(row["missing_by_date"][1]["shape_indices"], [1,3,4,6])

    def test_diagnostic_full_image_source_is_not_replaced_or_cropped(self):
        # Slide 16 is one diagnostic picture, not an inferred 'bite' slot.
        draft = self.item(16, 1, date=self.after, color="green")
        rendered = self.render([draft])
        row = rendered.manifest["slides"][15]
        self.assertEqual(row["source_shape_count"], 1)
        self.assertEqual(row["explicit_synthetic_inputs"], 1)
        self.assertEqual(row["missing_by_date"][0]["shape_indices"], [1])
        self.assertEqual(row["missing_by_date"][1]["shape_indices"], [])
        self.assertEqual(rendered.manifest["slides"][14]["explicit_synthetic_inputs"], 0)
        with Image.open(io.BytesIO(rendered.slides[15][1])) as slide:
            self.assertEqual(slide.format, "JPEG")
            original = load_reference_geometry()[15][0]
            x,y,w,h = _scaled_cell([original.x,original.y,original.width,
                                     original.height], PANEL_X[1])
            center=slide.getpixel((x+w//2,y+h//2))
            self.assertGreater(center[1], 100)

    def test_wrong_kind_date_shape_duplicates_are_rejected(self):
        good = self.item(2, 1)
        for invalid in (
            replace(good, source_kind="m"),
            replace(good, slide_number=31),
            replace(good, shape_index=0),
            replace(good, shape_index=5),
            replace(good, stage_date="2027-01-01"),
            replace(good, slide_number=True),
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.render([invalid])
        with self.assertRaises(ValueError):
            self.render([good,good])

    def test_draft_only_no_real_or_public_export_and_chronological_dates(self):
        good = self.item(2,1)
        for argument in (
            dict(preview_is_synthetic=False),
            dict(export_scope="public"),
        ):
            with self.assertRaises(PermissionError):
                self.render([good], **argument)
        with self.assertRaises(PermissionError):
            self.render([replace(good, synthetic_source=False)])
        for date_a, date_b in ((self.after,self.before), (self.before,self.before)):
            with self.assertRaises(ValueError):
                self.render(date_a=date_a,date_b=date_b)
        with self.assertRaises(ValueError):
            self.render([replace(good, mime_type="video/mp4")])
        with self.assertRaises(ValueError):
            self.render([replace(good, original=b"not an image")])

    def test_explicit_synthetic_text_only_at_source_text_shape(self):
        text = DraftCellAsset(self.before,1,1,"t",text="Synthetic label",
                              synthetic_source=True)
        output=self.render([text])
        self.assertEqual(output.manifest["slides"][0]["explicit_synthetic_inputs"],1)
        with self.assertRaises(ValueError):
            self.render([replace(text,text="patient\nmedical data")])
        with self.assertRaises(ValueError):
            self.render([replace(text,original=b"patient data")])
        with self.assertRaises(ValueError):
            self.render([replace(text,source_kind="p")])

    def test_unapproved_or_mismatched_map_fails_closed(self):
        import clinical_presentations.draft_30slide_renderer as module
        base=_reference_map()
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"map.json"
            for mutate in (
                lambda a: a.update(rendering_enabled=True),
                lambda a: a["slides"][0]["cells"][0].update(assigned_slot_id="face_neutral"),
                lambda a: a["slides"][1]["cells"][0].update(rect_emu=[0,0,100,100]),
                lambda a: a["slides"][0].update(two_date_layout_approved=True),
            ):
                snapshot=json.loads(json.dumps(base))
                mutate(snapshot)
                target.write_text(json.dumps(snapshot),encoding="utf-8")
                with patch.object(module, "MAP_PATH", target):
                    with self.assertRaises(RuntimeError):
                        self.render()

    def test_synthetic_revision_does_not_mutate_prior_in_memory_zip(self):
        first=self.item(2,1,color="red")
        initial=self.render([first])
        copy=bytes(initial.zip_bytes)
        added=self.item(2,1,date=self.after,color="blue")
        later=self.render([first,added])
        self.assertNotEqual(copy,later.zip_bytes)
        self.assertEqual(initial.zip_bytes,copy)
        self.assertEqual(hashlib.sha256(initial.slides[1][1]).hexdigest(),
                         initial.manifest["slides"][1]["jpeg_sha256"])
        self.assertEqual(self.render([first]).zip_bytes,copy)

    def test_no_production_registration_or_sensitive_source_copies(self):
        base=Path(__file__).resolve().parents[1]
        for filename in ("app.py","server.py"):
            self.assertNotIn("draft_30slide_renderer",(base/filename).read_text(encoding="utf-8"))
        local=(Path(__file__).with_name("draft_30slide_renderer.py")
               .read_text(encoding="utf-8"))
        for disallowed in ("AZ_CP_004_SYNTHETIC_SENTINEL_DO_NOT_COPY", "patient_name =", "social security number"):
            self.assertNotIn(disallowed, local)


if __name__ == "__main__":
    unittest.main()
