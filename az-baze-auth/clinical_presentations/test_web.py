"""Isolated Flask browser contract, never AZ BAZE Production."""
import io
import os
import re
import sqlite3
import tempfile
import unittest

from flask import Flask
from PIL import Image

from clinical_presentations import case_store
from clinical_presentations.web import make_blueprint


def sample_photo():
    picture = Image.new("RGB", (160, 200), (30, 80, 140))
    memory = io.BytesIO()
    picture.save(memory, "PNG")
    return memory.getvalue()


class FormRoutesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "clinical-test.db")
        with sqlite3.connect(self.path) as db:
            case_store.init_schema(db)
        self.actor = 7
        self.scope = "clinic-a"
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(TESTING=True, SECRET_KEY="synthetic-source-only-key")
        self.app.register_blueprint(make_blueprint(
            trusted_principal=lambda: (self.actor, self.scope),
            open_database=lambda: sqlite3.connect(self.path),
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        ))
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def csrf(self):
        response = self.client.get("/clinical-presentations")
        self.assertEqual(response.status_code, 200)
        found = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(found)
        return found.group(1).decode()

    def create_case(self):
        res = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": self.csrf(), "case_code": "CASE_001",
            "doctor_label": "Врач тестовый", "actor_id": "999",
            "scope_key": "clinic-b",
        })
        self.assertEqual(res.status_code, 303)
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT id,scope_key,created_by FROM cp_cases").fetchone()
        self.assertEqual(row[1:], ("clinic-a", 7))
        return row[0]

    def test_create_case_and_stage_and_upload_from_form(self):
        case_id = self.create_case()
        token = self.csrf()
        res = self.client.post(f"/clinical-presentations/cases/{case_id}/stages",
                               data={"csrf_token": token, "stage_date": "2026-01-01"})
        self.assertEqual(res.status_code, 303)
        with sqlite3.connect(self.path) as db:
            stage_id = db.execute("SELECT id FROM cp_stages").fetchone()[0]
        res = self.client.post(f"/clinical-presentations/cases/{case_id}/photos",
                               data={
                                   "csrf_token": token,
                                   "stage_id": stage_id, "slot_id": "face_neutral",
                                   "photo": (io.BytesIO(sample_photo()), "synthetic.png",
                                             "image/png"),
                               }, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 303)
        page = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"face_neutral", page.data)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0], 1)

    def test_csrf_required_for_every_write(self):
        response = self.client.post("/clinical-presentations/cases",
                                    data={"case_code": "CASE_002", "doctor_label": "X"})
        self.assertEqual(response.status_code, 403)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cp_cases").fetchone()[0], 0)

    def test_scope_and_explicit_case_access_checked_on_direct_url(self):
        case_id = self.create_case()
        self.actor = 99
        page = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(page.status_code, 404)
        deny = self.client.post(f"/clinical-presentations/cases/{case_id}/stages",
                                data={"csrf_token": self.csrf(), "stage_date": "2026-04-04"})
        self.assertEqual(deny.status_code, 404)
        self.actor, self.scope = 7, "clinic-b"
        page = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(page.status_code, 404)

    def test_bad_image_does_not_create_media(self):
        case_id = self.create_case()
        with sqlite3.connect(self.path) as db:
            sid = case_store.add_stage(
                db, case_id=case_id, scope_key="clinic-a",
                actor_id=7, stage_date="2026-01-01")
        result = self.client.post(f"/clinical-presentations/cases/{case_id}/photos",
                                  data={
                                      "csrf_token": self.csrf(), "stage_id": sid,
                                      "slot_id": "face_neutral",
                                      "photo": (io.BytesIO(b"fake"), "bad.png", "image/png"),
                                  }, content_type="multipart/form-data")
        self.assertEqual(result.status_code, 400)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
