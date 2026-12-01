"""AZ-CP-002 HTTP tests: strictly synthetic, temporary SQLite, no AZ BAZE registration."""
from __future__ import annotations

import hashlib
import io
import os
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from flask import Flask
from PIL import Image

from clinical_presentations import case_store, encrypted_store
from clinical_presentations.secure_web import (
    make_secure_blueprint, MAX_MULTIPART_OVERHEAD,
)
from clinical_presentations.engine import MAX_IMAGE_BYTES


def sample_image(color):
    picture = Image.new("RGB", (240, 280), color)
    stream = io.BytesIO()
    picture.save(stream, format="PNG")
    return stream.getvalue()


class SecureHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.med_path = os.path.join(self.temp.name, "private-clinical.db")
        self.auth_path = os.path.join(self.temp.name, "auth.db")
        with sqlite3.connect(self.med_path) as db:
            case_store.init_schema(db)
            encrypted_store.init_schema(db)
        self.auth = sqlite3.connect(self.auth_path)
        self.auth.executescript("""
            CREATE TABLE users(
                id INTEGER PRIMARY KEY, full_name TEXT NOT NULL,
                active INTEGER NOT NULL, must_change_password INTEGER NOT NULL
            );
            INSERT INTO users VALUES(7,'Создатель',1,0);
            INSERT INTO users VALUES(8,'Просмотр',1,0);
            INSERT INTO users VALUES(9,'Другой',1,0);
            INSERT INTO users VALUES(10,'Выключенный',0,0);
        """)
        self.addCleanup(self.auth.close)
        self.actor = 7
        self.scope = "az-baze"
        self.creation_allowed = True
        self.av_allowed = True
        self.key_provider_error = None
        self.av_provider_error = None
        self.current_ring = encrypted_store.SecretKeyRing(
            write_key_id="synthetic-v1",
            keys={"synthetic-v1": bytes(range(32))},
        )
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(TESTING=True, SECRET_KEY="synthetic-not-for-production")
        # Only the stand-alone test Flask app registers the blueprint;
        # app.py/server.py and the working site are NEVER modified.
        self.app.register_blueprint(make_secure_blueprint(
            trusted_principal=lambda: (self.actor, self.scope),
            open_private_case_db=lambda: sqlite3.connect(self.med_path),
            existing_auth_db=lambda: self.auth,
            explicit_create_permission=lambda: self.creation_allowed and self.actor == 7,
            encryption_keyring=self.keyring_provider,
            local_antivirus_scan=self.antivirus_provider,
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
            synthetic_test_font=True,
        ))
        self.client = self.app.test_client()

    def keyring_provider(self):
        if self.key_provider_error is not None:
            raise self.key_provider_error
        return self.current_ring

    def antivirus_provider(self, raw, mime_type):
        if self.av_provider_error is not None:
            raise self.av_provider_error
        return self.av_allowed

    def db(self):
        return sqlite3.connect(self.med_path)

    def csrf(self):
        response = self.client.get("/clinical-presentations")
        self.assertEqual(response.status_code, 200)
        matched = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(matched)
        return matched.group(1).decode()

    def existing_token(self):
        with self.client.session_transaction() as state:
            return state["_cp_csrf"]

    def create_case(self):
        token = self.csrf()
        result = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": token,
            "case_code": "CASE_ABC", "doctor_label": "Врач синтетический",
            "actor_id": "999", "scope_key": "another-clinic",
        })
        self.assertEqual(result.status_code, 303)
        with self.db() as db:
            case_id, scope, actor = db.execute(
                "SELECT id,scope_key,created_by FROM cp_cases"
            ).fetchone()
        self.assertEqual((scope, actor), ("az-baze", 7))
        return case_id

    def stage(self, case_id, day):
        result = self.client.post(
            f"/clinical-presentations/cases/{case_id}/stages",
            data={"csrf_token": self.csrf(), "stage_date": day},
        )
        self.assertEqual(result.status_code, 303)
        with self.db() as db:
            return db.execute(
                "SELECT id FROM cp_stages WHERE case_id=? AND stage_date=?",
                (case_id, day),
            ).fetchone()[0]

    def upload(self, cid, sid, raw=None, **data):
        return self.client.post(
            f"/clinical-presentations/cases/{cid}/photos",
            data={
                "csrf_token": self.existing_token(), "stage_id": sid,
                "slot_id": "face_neutral",
                "photo": (io.BytesIO(raw if raw is not None else sample_image("blue")),
                          "synthetic.png", "image/png"),
                **data,
            }, content_type="multipart/form-data",
        )

    def two_photos(self):
        cid = self.create_case()
        first = self.stage(cid, "2026-01-01")
        second = self.stage(cid, "2026-10-01")
        self.assertEqual(self.upload(cid, first, sample_image("red")).status_code, 303)
        self.assertEqual(self.upload(cid, second, sample_image("blue")).status_code, 303)
        return cid, first, second

    def render(self, cid):
        res = self.client.post(
            f"/clinical-presentations/cases/{cid}/versions",
            data={"csrf_token": self.existing_token(),
                  "date_a": "2026-01-01", "date_b": "2026-10-01"},
        )
        self.assertEqual(res.status_code, 303)
        with self.db() as db:
            return db.execute(
                "SELECT id FROM cp_enc_versions WHERE case_id=? ORDER BY version DESC",
                (cid,),
            ).fetchone()[0]

    def test_only_ciphertext_is_stored_in_database_and_timeline_is_encrypted(self):
        cid, sid, _ = self.two_photos()
        original = sample_image("red")
        with self.db() as db:
            encrypted = db.execute(
                "SELECT ciphertext,sha256,nonce FROM cp_enc_originals "
                "WHERE stage_id=?", (sid,),
            ).fetchone()
            self.assertNotEqual(encrypted[0], original)
            self.assertFalse(encrypted[0].startswith(b"\x89PNG"))
            self.assertNotIn(original, encrypted[0])
            self.assertEqual(encrypted[1], hashlib.sha256(original).hexdigest())
            self.assertEqual(len(encrypted[2]), 12)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_media").fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_versions").fetchone()[0], 0)
        page = self.client.get(f"/clinical-presentations?case={cid}")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"face_neutral", page.data)
        self.assertEqual(page.headers["Cache-Control"], "no-store, private")

    def test_immutable_encrypted_zip_and_direct_jpeg(self):
        cid, _first, second = self.two_photos()
        version1 = self.render(cid)
        url = f"/clinical-presentations/cases/{cid}/versions/{version1}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/zip")
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")
        zip1 = response.data
        self.assertTrue(zip1.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(zip1)) as archive:
            manifest = __import__("json").loads(archive.read("manifest.json"))
            name = manifest["slides"][0]["jpeg"]
            expected = archive.read(name)
        jpeg = self.client.get(url + "/slides/" + name)
        self.assertEqual(jpeg.status_code, 200)
        self.assertEqual(jpeg.mimetype, "image/jpeg")
        self.assertEqual(jpeg.data, expected)
        self.assertEqual(jpeg.headers["Cache-Control"], "no-store, private")
        self.assertEqual(self.client.get(url + "/slides/../../x").status_code, 404)
        self.assertEqual(self.client.get(url + "/slides/01-not_real.jpg").status_code, 404)
        self.assertEqual(self.upload(cid, second, sample_image("green")).status_code, 303)
        version2 = self.render(cid)
        self.assertNotEqual(version1, version2)
        self.assertEqual(self.client.get(url).data, zip1)
        self.assertNotEqual(self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/{version2}"
        ).data, zip1)
        with self.db() as db:
            for table, field in (("cp_media", "original_bytes"),
                                 ("cp_versions", "zip_bytes")):
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM " + table).fetchone()[0], 0)
            saved = db.execute("SELECT ciphertext FROM cp_enc_versions").fetchone()[0]
            self.assertFalse(saved.startswith(b"PK"))
            self.assertNotIn(zip1, saved)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_enc_versions").fetchone()[0], 2)

    def test_case_acl_is_checked_on_every_endpoint_and_revocation(self):
        cid, first, second = self.two_photos()
        vid = self.render(cid)
        token = self.existing_token()
        with self.db() as db:
            case_store.grant(
                db, case_id=cid, scope_key="az-baze", actor_id=7,
                recipient_id=8, capabilities=("view",),
            )
        self.actor = 8
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case={cid}").status_code, 200)
        self.assertEqual(self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/{vid}").status_code, 404)
        self.assertEqual(self.client.post(
            f"/clinical-presentations/cases/{cid}/versions", data={
                "csrf_token": token, "date_a": "2026-01-01", "date_b": "2026-10-01",
            }).status_code, 404)
        self.assertEqual(self.upload(cid, first).status_code, 404)
        self.actor = 9
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case={cid}").status_code, 404)
        self.actor = 7
        with self.db() as db:
            db.execute("DELETE FROM cp_access WHERE case_id=? AND actor_id=7 "
                       "AND capability='export'", (cid,))
        self.assertEqual(self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/{vid}").status_code, 404)
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case={cid}").status_code, 200)

    def test_forged_scope_and_actor_cannot_cross_cases(self):
        cid, *_ = self.two_photos()
        self.scope = "other-tenant"
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case={cid}").status_code, 404)
        self.actor, self.scope = 7, "az-baze"
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case=some-other-case").status_code, 404)
        self.creation_allowed = False
        self.assertEqual(self.client.post(
            "/clinical-presentations/cases",
            data={"csrf_token": self.existing_token(),
                  "case_code": "FORGED", "doctor_label": "X",
                  "clinical_presentations_create": "1"},
        ).status_code, 403)

    def test_csrf_and_av_block_without_plaintext_or_partial_event(self):
        cid = self.create_case()
        sid = self.stage(cid, "2026-01-01")
        with self.db() as db:
            before = db.execute("SELECT COUNT(*) FROM cp_audit").fetchone()[0]
        self.assertEqual(self.client.post(
            f"/clinical-presentations/cases/{cid}/stages",
            data={"stage_date": "2026-02-01"},
        ).status_code, 403)
        self.av_allowed = False
        self.assertEqual(self.upload(cid, sid).status_code, 404)
        with self.db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_audit").fetchone()[0], before)
        self.av_allowed = True
        self.assertEqual(self.upload(cid, sid, b"not-an-image").status_code, 400)
        with self.db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)

    def test_missing_av_scan_refuses_upload_without_writing(self):
        cid = self.create_case()
        sid = self.stage(cid, "2026-01-01")
        # The AV gate is supplied only through a trusted dependency; direct
        # storage entrypoint must also reject the omitted callback.
        with self.db() as db:
            with self.assertRaisesRegex(RuntimeError, "scanner is required"):
                encrypted_store.add_original(
                    db, self.current_ring, case_id=cid, scope_key="az-baze",
                    actor_id=7, stage_id=sid, slot_id="face_neutral",
                    original=sample_image("red"), mime_type="image/png",
                )
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)

    def test_incomplete_or_wrong_key_is_never_returned(self):
        cid, *_ = self.two_photos()
        vid = self.render(cid)
        self.current_ring = encrypted_store.SecretKeyRing(
            write_key_id="wrong",
            keys={"wrong": bytes(range(32, 64))},
        )
        denied = self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/{vid}"
        )
        self.assertEqual(denied.status_code, 503)
        self.assertNotIn(b"key", denied.data.lower())
        self.assertNotIn(b"synthetic-v1", denied.data)
        self.assertEqual(denied.headers["Cache-Control"], "no-store, private")

    def test_corrupted_encrypted_version_fails_closed_over_http(self):
        cid, *_ = self.two_photos()
        vid = self.render(cid)
        with self.db() as db:
            audit_before = db.execute(
                "SELECT COUNT(*) FROM cp_audit").fetchone()[0]
            db.execute(
                "UPDATE cp_enc_versions SET ciphertext=? WHERE id=?",
                (b"tampered encrypted zip", vid),
            )
        response = self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/{vid}"
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"ciphertext", response.data.lower())
        self.assertNotIn(b"tampered", response.data.lower())
        with self.db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_audit").fetchone()[0], audit_before)

    def test_mixed_auth_and_medical_database_fails_closed(self):
        # A separate synthetic Flask app wired to the WRONG database must
        # never create clinical tables or disclose medical content.
        untrusted = Flask("mixed-clinical", template_folder="../templates")
        untrusted.config.update(TESTING=True, SECRET_KEY="synthetic-wrong-db")
        untrusted.register_blueprint(make_secure_blueprint(
            trusted_principal=lambda: (7, "az-baze"),
            open_private_case_db=lambda: sqlite3.connect(self.auth_path),
            existing_auth_db=lambda: self.auth,
            explicit_create_permission=lambda: True,
            encryption_keyring=lambda: self.current_ring,
            local_antivirus_scan=lambda raw, mime: True,
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
            synthetic_test_font=True,
        ))
        response = untrusted.test_client().get("/clinical-presentations")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"users", response.data)
        with sqlite3.connect(self.auth_path) as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'cp_%'"
            ).fetchone()[0], 0)

    def test_acl_manager_uses_existing_auth_db_without_default_admin_bypass(self):
        cid = self.create_case()
        result = self.client.post(
            f"/clinical-presentations/cases/{cid}/access", data={
                "csrf_token": self.existing_token(),
                "recipient_id": "8", "capability": ["view"], "action": "grant",
            })
        self.assertEqual(result.status_code, 303)
        self.actor = 8
        page = self.client.get(f"/clinical-presentations?case={cid}")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("Доступ к кейсу".encode(), page.data)
        self.assertEqual(self.client.post(
            f"/clinical-presentations/cases/{cid}/access", data={
                "csrf_token": self.existing_token(),
                "recipient_id": "9", "capability": ["manage"], "action": "grant",
            }).status_code, 404)

    def test_keyring_provider_valueerror_returns_sanitized_503(self):
        cid, _, second = self.two_photos()
        vid = self.render(cid)
        with self.db() as db:
            before = tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                           for table in ("cp_enc_originals", "cp_enc_versions", "cp_audit"))
        self.key_provider_error = ValueError("sensitive synthetic key-id")
        responses = (
            self.upload(cid, second),
            self.client.post(f"/clinical-presentations/cases/{cid}/versions", data={
                "csrf_token": self.existing_token(),
                "date_a": "2026-01-01", "date_b": "2026-10-01",
            }),
            self.client.get(f"/clinical-presentations/cases/{cid}/versions/{vid}"),
            self.client.get(
                f"/clinical-presentations/cases/{cid}/versions/{vid}/slides/01-test.jpg"
            ),
        )
        for result in responses:
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.headers["Cache-Control"], "no-store, private")
            self.assertNotIn(b"sensitive", result.data.lower())
        with self.db() as db:
            after = tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                          for table in ("cp_enc_originals", "cp_enc_versions", "cp_audit"))
        self.assertEqual(after, before)

    def test_antivirus_provider_failures_are_503_without_writes(self):
        cid = self.create_case()
        sid = self.stage(cid, "2026-01-01")
        with self.db() as db:
            before = db.execute("SELECT COUNT(*) FROM cp_audit").fetchone()[0]
        self.av_provider_error = ValueError("synthetic scanner failure sensitive")
        failed = self.upload(cid, sid)
        self.assertEqual(failed.status_code, 503)
        self.assertNotIn(b"sensitive", failed.data.lower())
        self.av_provider_error = None
        self.av_allowed = None
        invalid = self.upload(cid, sid)
        self.assertEqual(invalid.status_code, 503)
        with self.db() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_audit").fetchone()[0], before)
        self.av_allowed = True
        self.assertEqual(self.upload(cid, sid).status_code, 303)

    def test_protected_cache_policy_covers_redirects_and_all_error_statuses(self):
        token = self.csrf()
        created = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": token, "case_code": "CACHE_01", "doctor_label": "Synthetic",
        })
        self.assertEqual(created.status_code, 303)
        with self.db() as db:
            cid = db.execute(
                "SELECT id FROM cp_cases WHERE case_code='CACHE_01'"
            ).fetchone()[0]
        invalid_form = self.client.post(
            f"/clinical-presentations/cases/{cid}/access",
            data={"csrf_token": token, "action": "invalid"},
        )
        denied = self.client.post(
            f"/clinical-presentations/cases/{cid}/stages",
            data={"stage_date": "2026-01-01"},
        )
        missing = self.client.get("/clinical-presentations?case=unknown")
        oversized = self.client.post(
            f"/clinical-presentations/cases/{cid}/photos",
            data={"csrf_token": token},
            environ_overrides={
                "CONTENT_LENGTH": str(MAX_IMAGE_BYTES + MAX_MULTIPART_OVERHEAD + 1),
            },
        )
        with patch(
            "clinical_presentations.secure_web.encrypted_store.read_secure_version",
            return_value=b"not a zip",
        ):
            broken_archive = self.client.get(
                f"/clinical-presentations/cases/{cid}/versions/test/slides/01-test.jpg"
            )
        self.key_provider_error = ValueError("synthetic unavailable key")
        unavailable = self.client.get(
            f"/clinical-presentations/cases/{cid}/versions/test"
        )
        for expected_status, result in (
            (303, created), (400, invalid_form), (403, denied),
            (404, missing), (409, broken_archive), (413, oversized),
            (503, unavailable),
        ):
            self.assertEqual(result.status_code, expected_status)
            self.assertEqual(result.headers.get("Cache-Control"), "no-store, private")

    def test_no_production_registration_no_live_ddl(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        app = (root / "app.py").read_text(encoding="utf-8")
        server = (root / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("make_secure_blueprint", app)
        self.assertNotIn("make_secure_blueprint", server)
        self.assertNotIn("register_blueprint(build_source_only_adapter", app)
        self.assertNotIn("register_blueprint(make_secure_blueprint", app)


if __name__ == "__main__":
    unittest.main()
