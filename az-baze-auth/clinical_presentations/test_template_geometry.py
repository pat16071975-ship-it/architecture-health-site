"""Nonclinical verification of exact geometry extracted from source PPTX."""
import unittest
import json
from pathlib import Path

from clinical_presentations.template_geometry import (
    CANVAS_EMU, REFERENCE_SHA256, load_reference_geometry,
)


class GeometryTests(unittest.TestCase):
    def test_exact_30_slide_source_layout(self):
        slides = load_reference_geometry()
        self.assertEqual(len(slides), 30)
        self.assertEqual(CANVAS_EMU, (12192000, 6858000))
        self.assertEqual(REFERENCE_SHA256, "6f927afb929b0b606bbab869f0c5a02fa899ba7df2a7ab71985829dafc199ecb")
        self.assertEqual([len(s) for s in slides],
                         [4,4,3,3,2,6,2,5,8,6,1,1,1,2,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1])
        self.assertEqual(sum(len(s) for s in slides), 64)

    def test_reference_videos_and_medical_bytes_never_enter_mapping(self):
        slides = load_reference_geometry()
        self.assertEqual(sum(x.kind == "m" for s in slides for x in s), 10)
        self.assertEqual([sum(x.kind == "m" for x in s) for s in slides[7:10]],
                         [3, 4, 3])
        self.assertTrue(all(x.kind != "m" for s in slides[:7] + slides[10:] for x in s))

    def test_original_precise_photo_grid(self):
        slides = load_reference_geometry()
        first_picture = [s for s in slides[0] if s.kind == "p"]
        self.assertEqual(len(first_picture), 1)
        self.assertEqual((first_picture[0].x, first_picture[0].y,
                          first_picture[0].width, first_picture[0].height),
                         (290962, 218531, 6360611, 6420938))
        self.assertEqual([s.x for s in slides[1] if s.kind == "p"],
                         [135888, 9195815, 6248890, 3235986])
        # Preserve file order; spatial order can be explicitly computed.
        self.assertNotEqual([s.x for s in slides[1]],
                            sorted(s.x for s in slides[1]))



class SlideSourceMapTests(unittest.TestCase):
    """SOURCE-ONLY: protect reference geometry, not a medical assignment."""

    @classmethod
    def setUpClass(cls):
        source = Path(__file__).with_name("template_slide_map_v1.json")
        cls.source_map = json.loads(source.read_text(encoding="utf-8"))

    def test_exact_30_slide_64_shape_map_matches_reference_geometry(self):
        meta = self.source_map
        self.assertEqual(meta["reference"]["slide_count"], 30)
        self.assertEqual(meta["reference"]["canvas_emu"], list(CANVAS_EMU))
        slides = load_reference_geometry()
        self.assertEqual(len(meta["slides"]), len(slides))
        observed = {"picture": 0, "video": 0, "text": 0}
        for number, (mapped, originals) in enumerate(zip(meta["slides"], slides), 1):
            self.assertEqual(mapped["slide_number"], number)
            self.assertEqual(len(mapped["cells"]), len(originals))
            counts = {"picture": 0, "video": 0, "text": 0}
            for position, (cell, reference) in enumerate(zip(mapped["cells"], originals), 1):
                self.assertEqual(cell["shape_index"], position)
                self.assertEqual(cell["source_kind"], reference.kind)
                self.assertEqual(cell["rect_emu"], [reference.x, reference.y,
                                                    reference.width, reference.height])
                name = {"p": "picture", "m": "video", "t": "text"}[reference.kind]
                counts[name] += 1
                observed[name] += 1
            self.assertEqual(mapped["source_counts"], counts)
        self.assertEqual(observed, {"picture": 42, "video": 10, "text": 12})
        self.assertEqual(meta["reference"]["shape_totals"], observed)

    def test_no_undocumented_binding_or_render_activation(self):
        meta = self.source_map
        self.assertFalse(meta["rendering_enabled"])
        self.assertEqual(meta["map_status"],
                         "SOURCE_ONLY_DRAFT_PENDING_OWNER_AND_CLINICIAN_APPROVAL")
        for slide in meta["slides"]:
            self.assertFalse(slide["cell_bindings_approved"])
            self.assertFalse(slide["two_date_layout_approved"])
            self.assertIsNone(slide["required_cells"])
            self.assertTrue(slide["unresolved_code"])
            for cell in slide["cells"]:
                self.assertIsNone(cell["assigned_slot_id"])
                self.assertNotIn("source_bytes", cell)
                self.assertNotIn("source_text", cell)
                self.assertNotIn("patient_name", cell)

    def test_video_blocks_and_caption_ambiguity_preserved(self):
        items = self.source_map["slides"]
        self.assertEqual([x["source_counts"]["video"] for x in items[7:10]],
                         [3, 4, 3])
        self.assertEqual([len(x["visible_caption_labels"]) for x in items[7:10]],
                         [2, 4, 3])
        self.assertEqual(items[7]["unresolved_code"],
                         "THIRD_VIDEO_AND_CAPTION_ASSOCIATION_UNRESOLVED")
        self.assertTrue(all(x["source_counts"]["video"] == 0
                            for x in items[:7] + items[10:]))
        self.assertEqual(len(items[0]["cells"]), 4)
        self.assertEqual(items[0]["source_counts"],
                         {"picture": 1, "video": 0, "text": 3})

    def test_slide_candidates_are_not_approved_seed_shape_slots(self):
        config = json.loads(Path(__file__).with_name(
            "seed_protocol.json").read_text(encoding="utf-8"))
        self.assertEqual(config["status"], "SEED_ONLY_PENDING_SLOT_TO_SLIDE_MATCH")
        known = {slot["id"] for slot in config["slots"]}
        self.assertEqual(len(known), 23)
        for slide in self.source_map["slides"]:
            self.assertTrue(set(slide["seed_slot_candidates"]).issubset(known))
        self.assertTrue(all(not slide["seed_slot_candidates"]
                            for slide in self.source_map["slides"][10:]))
        self.assertEqual(self.source_map["slides"][5]["source_counts"]["picture"], 6)
        self.assertEqual(len(self.source_map["slides"][5]["seed_slot_candidates"]), 3)


if __name__ == "__main__":
    unittest.main()
