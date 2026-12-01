"""Nonclinical verification of exact geometry extracted from source PPTX."""
import unittest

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


if __name__ == "__main__":
    unittest.main()
