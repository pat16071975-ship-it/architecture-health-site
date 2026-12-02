"""Synthetic end-to-end SOURCE-ONLY tests for protected 30-slide AZ BAZE editor.

Uses isolated temporary encrypted SQLite and existing Flask Blueprint. No
patient media, no real key provider, no remote access or production registration.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sqlite3
import unittest
from urllib.parse import parse_qs, urlparse
import zipfile

from PIL import Image

from clinical_presentations import protected_30slide
from clinical_presentations.test_secure_web import SecureHTTPTests
from clinical_presentations.template_geometry import load_reference_geometry


def fake_png(color="#3a8bb5"):
    pic = Image.new("RGB", (320, 240), color)
    buf = io.BytesIO()
    pic.save(buf, "PNG")
    return buf.getvalue()


class Protected30EditorTests(unittest.TestCase):
    def setUp(self):
        self.fixture = SecureHTTPTests(methodName="test_only_ciphertext_is_stored_in_database_and_timeline_is_encrypted")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.client = self.fixture.client
        self.csrf = self.fixture.csrf()
        response = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": self.csrf,
            "case_code": "SYNTHETIC_30", "doctor_label": "Test clinician",
        })
        self.assertEqual(response.status_code, 303)
        self.case = parse_qs(urlparse(response.location).query)["case"][0]

    def stage(self, d):
        response = self.client.post(
            f"/clinical-presentations/cases/{self.case}/editor/stages",
            data={"csrf_token": self.csrf,
                  "stage_date": d, "stage_label": "Test stage"},
        )
        self.assertEqual(response.status_code, 303)
        conn = sqlite3.connect(self.fixture.med_path)
        try:
            return conn.execute("SELECT id FROM cp_stages WHERE case_id=? AND stage_date=?",
                                (self.case, d)).fetchone()[0]
        finally:
            conn.close()

    def upload(self, stage, *, slide=2, shape=1, confirmed=False, color="#3a8bb5"):
        data = {"csrf_token": self.csrf, "stage_id": stage,
                "slide": str(slide), "shape": str(shape),
                "photo": (io.BytesIO(fake_png(color)), "synthetic.png")}
        if confirmed:
            data["confirm_still"] = "yes"
        return self.client.post(
            f"/clinical-presentations/cases/{self.case}/editor/assets",
            data=data, content_type="multipart/form-data",
        )

    def last_original(self, stage, slot):
        conn = sqlite3.connect(self.fixture.med_path)
        try:
            return conn.execute(
                "SELECT id,revision,sha256 FROM cp_enc_originals "
                "WHERE case_id=? AND stage_id=? AND slot_id=? "
                "ORDER BY revision DESC LIMIT 1",
                (self.case, stage, slot),
            ).fetchone()
        finally:
            conn.close()

    def private_snapshot(self):
        """Read-only byte and logical snapshots: rejection must write NOTHING."""
        conn = sqlite3.connect(self.fixture.med_path)
        try:
            rows = (
                conn.execute("SELECT * FROM cp_enc_originals ORDER BY id").fetchall(),
                conn.execute("SELECT * FROM cp_enc_versions ORDER BY id").fetchall(),
                conn.execute("SELECT * FROM cp_audit ORDER BY rowid").fetchall(),
            )
        finally:
            conn.close()
        return Path(self.fixture.med_path).read_bytes(), rows

    def _assert_legacy_slots_denied_without_write(self, slot_ids):
        stage_id = self.stage("2026-04-04")
        before = self.private_snapshot()
        # If any rejected request reaches AV, the response would change to 503.
        self.fixture.av_provider_error = RuntimeError("synthetic: AV must not run")
        for slot in slot_ids:
            with self.subTest(slot=slot):
                response = self.client.post(
                    f"/clinical-presentations/cases/{self.case}/photos",
                    data={
                        "csrf_token": self.csrf, "stage_id": stage_id,
                        "slot_id": slot, "confirm_still": "yes",
                        "photo": (io.BytesIO(fake_png()), "synthetic.png", "image/png"),
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(self.private_snapshot(), before)
        self.fixture.av_provider_error = None
        # The dedicated protected editor continues to accept the correct types.
        return stage_id

    def test_legacy_photos_cannot_write_cp30_text_or_invalid_cells(self):
        stage_id = self._assert_legacy_slots_denied_without_write(
            ("cp30_t_01_01", "cp30_t_01_99", "cp30_unsupported")
        )
        result = self.client.post(
            f"/clinical-presentations/cases/{self.case}/editor/text",
            data={"csrf_token": self.csrf, "stage_id": stage_id,
                  "slide": "1", "shape": "1", "label": "Synthetic caption"},
        )
        self.assertEqual(result.status_code, 303)
        self.assertEqual(self.last_original(stage_id, "cp30_t_01_01")[1], 1)

    def test_legacy_photos_cannot_write_cp30_picture_or_video_still(self):
        stage_id = self._assert_legacy_slots_denied_without_write(
            ("cp30_p_02_01", "cp30_m_08_01", "cp30_m_08_99")
        )
        self.assertEqual(self.upload(stage_id).status_code, 303)
        self.assertEqual(self.last_original(stage_id, "cp30_p_02_01")[1], 1)
        self.assertEqual(self.upload(stage_id, slide=8, shape=1).status_code, 404)
        self.assertEqual(self.upload(stage_id, slide=8, shape=1,
                                     confirmed=True).status_code, 303)
        self.assertEqual(self.last_original(stage_id, "cp30_m_08_01")[1], 1)

    def test_exact_64_source_positions_and_typed_slot_validation(self):
        counts = {"p": 0, "m": 0, "t": 0}
        for number, slide in enumerate(load_reference_geometry(), 1):
            for i, shape in enumerate(slide, 1):
                slot = protected_30slide.shape_slot(number, i)
                self.assertEqual(protected_30slide.parse_slot(slot),
                                 (shape.kind, number, i))
                counts[shape.kind] += 1
        self.assertEqual(counts, {"p": 42, "m": 10, "t": 12})
        for invalid in ("cp30_p_02_99", "cp30_m_02_01", "cp30_p_00_01",
                        "cp30_p_31_01", "../private", "cp30_x_02_01"):
            self.assertIsNone(protected_30slide.parse_slot(invalid))

    def test_editor_upload_text_video_confirmation_and_encrypted_originals(self):
        early, late = self.stage("2026-01-15"), self.stage("2026-11-15")
        page = self.client.get(f"/clinical-presentations/cases/{self.case}/editor?slide=2")
        self.assertEqual(page.status_code, 200)
        self.assertIn("30 слайдов".encode(), page.data)
        self.assertIn("Слайд 02".encode(), page.data)
        photo = self.upload(late)
        self.assertEqual(photo.status_code, 303)
        slot = protected_30slide.shape_slot(2, 1)
        first = self.last_original(late, slot)
        self.assertEqual(first[1], 1)
        self.assertEqual(self.upload(late, color="#ff6644").status_code, 303)
        second = self.last_original(late, slot)
        self.assertEqual(second[1], 2)
        self.assertNotEqual(first[2], second[2])
        # An original from revision 1 remains available and AES-sealed.
        original = self.client.get(
            f"/clinical-presentations/cases/{self.case}/editor/originals/{first[0]}")
        self.assertEqual(original.status_code, 200)
        self.assertTrue(original.data.startswith(b"\x89PNG"))
        self.assertIn("no-store", original.headers["Cache-Control"])
        self.assertNotIn(fake_png(), Path(self.fixture.med_path).read_bytes())
        # Synthetic text source is rasterized before AES-GCM encryption.
        text = self.client.post(f"/clinical-presentations/cases/{self.case}/editor/text", data={
            "csrf_token": self.csrf, "stage_id": early,
            "slide": "1", "shape": "1", "label": "Synthetic label",
        })
        self.assertEqual(text.status_code, 303)
        self.assertEqual(self.last_original(early, "cp30_t_01_01")[1], 1)
        # No video still without explicit physician confirmation.
        self.assertEqual(self.upload(late, slide=8, shape=1).status_code, 404)
        self.assertEqual(self.upload(late, slide=8, shape=1,
                                     confirmed=True).status_code, 303)
        self.assertEqual(self.last_original(late, "cp30_m_08_01")[1], 1)

    def test_first_examination_has_full_30_jpeg_export_without_fake_date(self):
        day = "2026-03-15"
        stage = self.stage(day)
        self.assertEqual(self.upload(stage).status_code, 303)
        page = f"/clinical-presentations/cases/{self.case}/editor"
        self.assertIn("Скачать 30 JPEG за одну дату".encode(),
                      self.client.get(page + "?slide=2").data)
        old = self.private_snapshot()
        preview = self.client.get(page + "/stage-preview",
                                  query_string={"date": day, "slide": "2"})
        self.assertEqual(preview.status_code, 200)
        self.assertIn("no-store", preview.headers["Cache-Control"])
        with Image.open(io.BytesIO(preview.data)) as img:
            self.assertEqual(img.size, (1920, 1080))
        data = {"csrf_token": self.csrf, "stage_date": day}
        export = self.client.post(page + "/stage-export", data=data)
        self.assertEqual(export.status_code, 200)
        self.assertIn("attachment", export.headers["Content-Disposition"])
        self.assertIn("no-store", export.headers["Cache-Control"])
        with zipfile.ZipFile(io.BytesIO(export.data)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["dates"], [day])
            self.assertEqual(manifest["spec"], "AZ-CP-SINGLE-DATE-V1")
            self.assertFalse(manifest["publication_approved"])
            self.assertEqual(len(archive.namelist()), 31)
            self.assertEqual(len(manifest["slides"]), 30)
            self.assertEqual(sum(r["source_shape_count"] for r in manifest["slides"]), 64)
            for row in manifest["slides"]:
                raw = archive.read(row["jpeg"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row["jpeg_sha256"])
                with Image.open(io.BytesIO(raw)) as img:
                    self.assertEqual(img.size, (1920, 1080))
            self.assertEqual(manifest["slides"][1]["sources"][0]["slot"],
                             "cp30_p_02_01")
        after = self.private_snapshot()
        self.assertEqual(after[1][:2], old[1][:2])  # originals and stored versions immutable
        self.assertEqual([row[3] for row in after[1][2][-2:]],
                         ["stage30.preview.read", "stage30.export.download"])
        self.assertEqual(len(after[1][2]), len(old[1][2]) + 2)
        self.assertEqual(self.client.get(page + "/stage-preview",
                        query_string={"date": day, "slide": "31"}).status_code, 400)
        self.assertEqual(self.client.get(page + "/stage-preview",
                        query_string={"date": "2026-03-16", "slide": "2"}).status_code, 404)
        self.assertEqual(self.client.post(page + "/stage-export",
                        data={"stage_date": day}).status_code, 403)
        self.fixture.actor = 8
        self.assertEqual(self.client.get(page + "/stage-preview",
                        query_string={"date": day, "slide": "2"}).status_code, 404)
        self.assertEqual(self.client.post(page + "/stage-export", data=data).status_code, 404)
        self.fixture.actor = 7
        self.assertEqual(self.private_snapshot(), after)
        self.stage("2026-11-15")
        self.assertEqual(self.client.post(page + "/render", data={
            "csrf_token": self.csrf, "before": day, "after": "2026-11-15",
        }).status_code, 303)

    def test_manual_alignment_keeps_original_and_requires_confirmation(self):
        date_stage = self.stage("2026-02-01")
        self.assertEqual(self.upload(date_stage).status_code, 303)
        slot = "cp30_p_02_01"
        source = self.last_original(date_stage, slot)
        endpoint = f"/clinical-presentations/cases/{self.case}/editor/align"
        values = {"csrf_token": self.csrf, "source_id": source[0],
                  "scale": "0.9", "dx": "0.1", "dy": "-0.1",
                  "rotation": "4"}
        self.assertEqual(self.client.post(endpoint, data=values).status_code, 404)
        self.assertEqual(self.last_original(date_stage, slot), source)
        approved = dict(values, confirm="yes")
        self.assertEqual(self.client.post(endpoint, data=approved).status_code, 303)
        current = self.last_original(date_stage, slot)
        self.assertEqual(current[1], 2)
        self.assertNotEqual(current[2], source[2])
        self.assertEqual(self.client.get(
            f"/clinical-presentations/cases/{self.case}/editor/originals/{source[0]}"
        ).status_code, 200)
        approved["scale"] = "50"
        self.assertEqual(self.client.post(endpoint, data=approved).status_code, 400)
        self.assertEqual(self.last_original(date_stage, slot), current)

    def test_30_jpeg_archive_version_history_and_cross_case_isolation(self):
        a, b = self.stage("2026-01-01"), self.stage("2026-12-01")
        self.assertEqual(self.upload(a).status_code, 303)
        self.assertEqual(self.upload(b, color="#b8583d").status_code, 303)
        form = {"csrf_token": self.csrf,
                "before": "2026-01-01", "after": "2026-12-01"}
        response = self.client.post(
            f"/clinical-presentations/cases/{self.case}/editor/render", data=form)
        self.assertEqual(response.status_code, 303)
        self.assertIn("/editor/versions/", response.location)
        version_id = response.location.rsplit("/", 1)[-1]
        historical = self.client.get(
            f"/clinical-presentations/cases/{self.case}/versions/{version_id}")
        self.assertEqual(historical.status_code, 200)
        initial_zip = historical.data
        with zipfile.ZipFile(io.BytesIO(initial_zip)) as archive:
            self.assertEqual(len(archive.namelist()), 31)
            self.assertEqual(len([s for s in archive.namelist() if s.endswith(".jpg")]), 30)
            self.assertIsNone(archive.testzip())
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["spec"], "AZ-CP-007")
            self.assertEqual(len(manifest["slides"]), 30)
            self.assertFalse(manifest["publication_approved"])
            self.assertEqual(manifest["dates"], ["2026-01-01", "2026-12-01"])
            with Image.open(io.BytesIO(archive.read("06-comparison.jpg"))) as img:
                self.assertEqual(img.size, (1920, 1080))
        # GET JPEG preview is authenticated, verified and no-store.
        link = f"/clinical-presentations/cases/{self.case}/editor/versions/{version_id}"
        self.assertEqual(self.client.get(link).status_code, 200)
        view = self.client.get(link + "/preview/02-comparison.jpg")
        self.assertEqual(view.status_code, 200)
        self.assertTrue(view.data.startswith(b"\xff\xd8"))
        self.fixture.actor = 8  # unrelated user/admin with no case ACL
        self.assertEqual(self.client.get(link).status_code, 404)
        self.assertEqual(self.client.get(
            f"/clinical-presentations/cases/{self.case}/editor").status_code, 404)
        self.fixture.actor = 7
        # New visit and upload does not touch the previous encrypted version.
        later = self.stage("2027-06-01")
        self.assertEqual(self.upload(later).status_code, 303)
        form["after"] = "2027-06-01"
        second = self.client.post(
            f"/clinical-presentations/cases/{self.case}/editor/render", data=form)
        self.assertEqual(second.status_code, 303)
        self.assertNotEqual(second.location, response.location)
        self.assertEqual(self.client.get(
            f"/clinical-presentations/cases/{self.case}/versions/{version_id}"
        ).data, initial_zip)
        # The protected case DB cannot expose raw original or ZIP bytes.
        raw_file = Path(self.fixture.med_path).read_bytes()
        self.assertNotIn(initial_zip[:100], raw_file)
        self.assertNotIn(fake_png(), raw_file)


if __name__ == "__main__":
    unittest.main()
