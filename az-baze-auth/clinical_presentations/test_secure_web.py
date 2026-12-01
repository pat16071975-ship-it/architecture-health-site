"""AZ-CP-002 synthetic HTTP regressions, no production data or live routes."""
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image
from flask import Flask, g

from clinical_presentations import case_store, encrypted_store
from clinical_presentations.integration import GLOBAL_PERMISSION
from clinical_presentations.secure_web import (
    _version_manifest, make_secure_blueprint, MAX_JPEG,
)


def photo(color):
    image = Image.new("RGB", (260, 300), color)
    result = io.BytesIO()
    image.save(result, "PNG")
    return result.getvalue()


class SecureClinicalHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.auth_path = root / "auth.sqlite"
        self.med_path = root / "private-case.sqlite"
        with sqlite3.connect(self.auth_path) as auth:
            auth.executescript("""
                CREATE TABLE users(
                  id INTEGER PRIMARY KEY,full_name TEXT NOT NULL,
                  active INTEGER NOT NULL,must_change_password INTEGER NOT NULL,
                  is_admin INTEGER NOT NULL
                );
                CREATE TABLE permissions(
                  user_id INTEGER NOT NULL,section TEXT NOT NULL,
                  PRIMARY KEY(user_id,section)
                );
                INSERT INTO users VALUES (7,'Врач тестовый',1,0,1);
                INSERT INTO users VALUES (8,'Сотрудник просмотра',1,0,0);
                INSERT INTO users VALUES (9,'Другой сотрудник',1,0,1);
                INSERT INTO users VALUES (10,'Неактивный',0,0,0);
            """)
        with sqlite3.connect(self.med_path) as db:
            case_store.init_schema(db)
            encrypted_store.init_schema(db)
            self.case = case_store.create_case(
                db, scope_key="az-baze", actor_id=7,
                case_code="CASE_100", doctor_label="Врач тестовый",
            )
            self.before = case_store.add_stage(
                db, case_id=self.case, scope_key="az-baze",
                actor_id=7, stage_date="2026-01-01",
            )
            self.after = case_store.add_stage(
                db, case_id=self.case, scope_key="az-baze",
                actor_id=7, stage_date="2026-11-01",
            )
        self.path_patch = patch.dict(
            os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(self.med_path)}
        )
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.user = {"id": 7, "active": 1, "must_change_password": 0}
        self.scope = "az-baze"
        self.antivirus_allow = True
        self.keyring_allow = True
        self.ring = encrypted_store.SecretKeyRing(
            write_key_id="synthetic-v1",
            keys={"synthetic-v1": bytes(range(32))},
        )
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(
            TESTING=True,
            SECRET_KEY="synthetic-clinical-http-only",
            MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        )

        @self.app.before_request
        def principal_from_synthetic_session():
            g.user = self.user

        def auth_db():
            if "synthetic_auth" not in g:
                g.synthetic_auth = sqlite3.connect(self.auth_path)
            return g.synthetic_auth

        @self.app.teardown_appcontext
        def close_auth(_err):
            db = g.pop("synthetic_auth", None)
            if db is not None:
                db.close()

        self.auth_db = auth_db
        self.open_db = lambda: sqlite3.connect(self.med_path)
        self.app.register_blueprint(make_secure_blueprint(
            trusted_principal=lambda: (
                g.user["id"] if g.user else None, self.scope,
            ),
            open_private_case_db=lambda: self.open_db(),
            existing_auth_db=auth_db,
            can_create_case=lambda: self._can_create(),
            external_key_ring=lambda: self.ring if self.keyring_allow else None,
            local_antivirus_scan=lambda raw, mime: self.antivirus_allow,
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
            _synthetic_test_fonts=True,
        ))
        self.client = self.app.test_client()
        with self.client.session_transaction() as state:
            state["csrf"] = "synthetic-csrf"

    def _can_create(self):
        if not self.user or self.user["active"] != 1 or self.user["must_change_password"] != 0:
            return False
        return self.auth_db().execute(
            "SELECT 1 FROM permissions WHERE user_id=? AND section=?",
            (self.user["id"], GLOBAL_PERMISSION),
        ).fetchone() is not None

    def _post(self, path, **data):
        return self.client.post(path, data={"csrf_token": "synthetic-csrf", **data})

    def _upload(self, stage, raw=None, **options):
        return self.client.post(
            f"/clinical-presentations/cases/{self.case}/photos",
            data={
                "csrf_token": "synthetic-csrf",
                "stage_id": stage, "slot_id": "face_neutral",
                "photo": (io.BytesIO(photo("red") if raw is None else raw),
                          "original.png", "image/png"),
                **options,
            },
            content_type="multipart/form-data",
        )

    def _build(self):
        return self._post(
            f"/clinical-presentations/cases/{self.case}/versions",
            date_a="2026-01-01", date_b="2026-11-01",
        )

    def _counts(self):
        with sqlite3.connect(self.med_path) as db:
            return {
                name: db.execute("SELECT COUNT(*) FROM " + name).fetchone()[0]
                for name in ("cp_media", "cp_versions",
                             "cp_enc_originals", "cp_enc_versions")
            }

    def _grant(self, actor_id, *rights):
        with sqlite3.connect(self.med_path) as db:
            for cap in rights:
                db.execute(
                    "INSERT INTO cp_access(case_id,actor_id,capability) VALUES(?,?,?)",
                    (self.case, actor_id, cap),
                )

    def test_real_az_baze_binding_rejects_inactive_untrusted_and_reset_users(self):
        from clinical_presentations.secure_integration import (
            build_secure_source_only_adapter,
        )
        secure = Flask(__name__, template_folder="../templates")
        secure.config.update(TESTING=True, SECRET_KEY="synthetic-binding-only")

        @secure.before_request
        def add_actual_principal():
            g.user = self.user

        def auth():
            if "synthetic_secure_auth" not in g:
                g.synthetic_secure_auth = sqlite3.connect(self.auth_path)
            return g.synthetic_secure_auth

        @secure.teardown_appcontext
        def close_auth(_err):
            connection = g.pop("synthetic_secure_auth", None)
            if connection is not None:
                connection.close()

        secure.register_blueprint(build_secure_source_only_adapter(
            existing_auth_db=auth,
            open_private_case_db=self.open_db,
            external_key_ring=lambda: self.ring,
            local_antivirus_scan=lambda payload, mime: True,
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        ))
        client = secure.test_client()
        with client.session_transaction() as state:
            state["csrf"] = "synthetic-csrf"

        for invalid in (
            None, {},
            {"id": "7", "active": 1, "must_change_password": 0},
            {"id": 7, "active": 0, "must_change_password": 0},
            {"id": 7, "active": 1, "must_change_password": 1},
        ):
            with self.subTest(user=invalid):
                self.user = invalid
                self.assertEqual(
                    client.get("/clinical-presentations").status_code, 403,
                )
        self.user = {"id": 7, "active": 1, "must_change_password": 0}
        self.assertEqual(client.get("/clinical-presentations").status_code, 200)
        # System-admin status does not imply the separate create permission.
        self.assertEqual(client.post(
            "/clinical-presentations/cases", data={
                "csrf_token": "synthetic-csrf", "case_code": "CASE_999",
                "doctor_label": "Врач тестовый",
            },
        ).status_code, 403)

    def test_isolated_blueprint_never_registered_in_global_auth_app(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("make_secure_blueprint", source)
        self.assertNotIn("build_secure_source_only_adapter", source)
        self.assertNotIn("register_blueprint(clinical_presentations", source)

    def test_encrypted_photo_and_internal_zip_end_to_end(self):
        self.assertEqual(self._upload(self.before).status_code, 303)
        self.assertEqual(self._upload(self.after, photo("blue")).status_code, 303)
        page = self.client.get(f"/clinical-presentations?case={self.case}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("История исследований".encode(), page.data)
        self.assertIn("Доступ к кейсу".encode(), page.data)
        counts = self._counts()
        self.assertEqual(counts, {"cp_media": 0, "cp_versions": 0,
                                  "cp_enc_originals": 2, "cp_enc_versions": 0})
        with sqlite3.connect(self.med_path) as db:
            rows = db.execute(
                "SELECT id,stage_id,ciphertext,sha256 FROM cp_enc_originals "
                "ORDER BY stage_id",
            ).fetchall()
            self.assertEqual(len(rows), 2)
            for _, _, ciphertext, sha in rows:
                self.assertNotIn(b"\x89PNG", ciphertext)
                self.assertEqual(len(sha), 64)

        built = self._build()
        self.assertEqual(built.status_code, 303)
        version_url = built.headers["Location"]
        self.assertIn("/versions/", version_url)
        downloaded = self.client.get(version_url)
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.data[:2], b"PK")
        self.assertEqual(downloaded.headers["Cache-Control"], "no-store, private")
        self.assertEqual(self._counts()["cp_versions"], 0)
        self.assertEqual(self._counts()["cp_enc_versions"], 1)
        with sqlite3.connect(self.med_path) as db:
            encrypted = db.execute(
                "SELECT ciphertext FROM cp_enc_versions"
            ).fetchone()[0]
            self.assertFalse(encrypted.startswith(b"PK"))
            self.assertNotIn(downloaded.data, encrypted)

        names, _ = _version_manifest(downloaded.data)
        self.assertEqual(len(names), 1)
        slides_url = version_url + "/slides/" + names[0]
        jpeg = self.client.get(slides_url)
        self.assertEqual(jpeg.status_code, 200)
        self.assertTrue(jpeg.data.startswith(b"\xff\xd8\xff"))
        index = self.client.get(f"/clinical-presentations?case={self.case}")
        self.assertIn(names[0].encode(), index.data)
        with sqlite3.connect(self.med_path) as db:
            actions = [row[0] for row in db.execute(
                "SELECT action FROM cp_audit ORDER BY id"
            )]
        self.assertIn("encrypted_original.added", actions)
        self.assertIn("encrypted_version.created", actions)
        self.assertIn("encrypted_version.read", actions)

    def test_more_recent_original_rebuild_keeps_old_immutable_zip(self):
        self._upload(self.before)
        self._upload(self.after, photo("blue"))
        old_url = self._build().headers["Location"]
        old_zip = self.client.get(old_url).data
        self._upload(self.after, photo("green"))
        new_url = self._build().headers["Location"]
        self.assertNotEqual(old_url, new_url)
        self.assertNotEqual(self.client.get(new_url).data, old_zip)
        self.assertEqual(self.client.get(old_url).data, old_zip)
        self.assertEqual(self._counts()["cp_enc_originals"], 3)
        self.assertEqual(self._counts()["cp_enc_versions"], 2)

    def test_download_original_requires_case_view_and_checks_integrity(self):
        self._upload(self.before)
        with sqlite3.connect(self.med_path) as db:
            oid = db.execute("SELECT id FROM cp_enc_originals").fetchone()[0]
        route = f"/clinical-presentations/cases/{self.case}/photos/{oid}"
        original = self.client.get(route)
        self.assertEqual(original.status_code, 200)
        self.assertEqual(original.data, photo("red"))
        self.user = {"id": 9, "active": 1, "must_change_password": 0}
        self.assertEqual(self.client.get(route).status_code, 404)
        self.user = {"id": 7, "active": 1, "must_change_password": 0}
        with sqlite3.connect(self.med_path) as db:
            db.execute("UPDATE cp_enc_originals SET sha256=? WHERE id=?",
                       ("0" * 64, oid))
        self.assertEqual(self.client.get(route).status_code, 503)

    def test_guest_revocation_and_direct_url_attack_blocked(self):
        self._upload(self.before)
        self._upload(self.after, photo("blue"))
        route = self._build().headers["Location"]
        self._grant(8, "view", "export")
        self.user = {"id": 8, "active": 1, "must_change_password": 0}
        self.assertEqual(self.client.get(route).status_code, 200)
        with sqlite3.connect(self.med_path) as db:
            db.execute("DELETE FROM cp_access WHERE actor_id=?", (8,))
        self.assertEqual(self.client.get(route).status_code, 404)
        self.assertEqual(self.client.get(
            "/clinical-presentations?case=" + self.case
        ).status_code, 404)
        self.user = {"id": 9, "active": 1, "must_change_password": 0}
        self.assertEqual(self.client.get(route).status_code, 404)

    def test_global_admin_without_explicit_create_cannot_create(self):
        with self.app.app_context():
            self.assertFalse(self._can_create())
        self.assertEqual(self._post(
            "/clinical-presentations/cases", case_code="CASE_200",
            doctor_label="Synthetic doctor",
        ).status_code, 403)
        with sqlite3.connect(self.auth_path) as db:
            db.execute("INSERT INTO permissions VALUES (?,?)",
                       (7, GLOBAL_PERMISSION))
        self.assertEqual(self._post(
            "/clinical-presentations/cases", case_code="CASE_200",
            doctor_label="Synthetic doctor", scope_key="forged",
            actor_id="8888",
        ).status_code, 303)
        with sqlite3.connect(self.med_path) as db:
            row = db.execute(
                "SELECT scope_key,created_by FROM cp_cases WHERE case_code='CASE_200'"
            ).fetchone()
        self.assertEqual(row, ("az-baze", 7))

    def test_missing_antivirus_or_key_denied_without_media_writes(self):
        self.antivirus_allow = False
        self.assertEqual(self._upload(self.before).status_code, 404)
        self.assertEqual(self._counts()["cp_enc_originals"], 0)
        self.antivirus_allow = True
        self.keyring_allow = False
        self.assertEqual(self._upload(self.before).status_code, 503)
        self.assertEqual(self._counts()["cp_enc_originals"], 0)

    def test_invalid_upload_size_csrf_and_no_global_limit_increase(self):
        self.assertEqual(self.client.post(
            f"/clinical-presentations/cases/{self.case}/photos",
            data={"stage_id": self.before},
        ).status_code, 403)
        self.assertEqual(self._post(
            f"/clinical-presentations/cases/{self.case}/stages",
            stage_date="2026-03-01", csrf_token="wrong",
        ).status_code, 403)
        too_big = b"x" * (12 * 1024 * 1024 + 1)
        response = self._upload(self.before, too_big)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self._counts()["cp_enc_originals"], 0)
        self.assertEqual(self.app.config["MAX_CONTENT_LENGTH"], 2 * 1024 * 1024)
        # 2.5 MB can reach the image validator rather than global 2 MiB.
        medium_invalid = b"x" * (2 * 1024 * 1024 + 100)
        self.assertEqual(self._upload(self.before, medium_invalid).status_code, 400)
        self.assertEqual(self._counts()["cp_enc_originals"], 0)

    def test_wrong_acl_source_missing_db_or_memory_fails_closed(self):
        with patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(self.auth_path)}):
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 503)
        with patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": ""}):
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 503)
        old = self.open_db
        self.open_db = lambda: sqlite3.connect(":memory:")
        try:
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 503)
        finally:
            self.open_db = old
        self.assertEqual(self._counts()["cp_enc_originals"], 0)

    def test_invalid_principal_and_bad_scope_denied_without_case_data(self):
        for user, scope in (
            (None, "az-baze"),
            ({"id": 7, "active": 1, "must_change_password": 0}, "other"),
            ({"id": 7, "active": 0, "must_change_password": 0}, "az-baze"),
        ):
            self.user, self.scope = user, scope
            if user is not None and user["active"] == 0:
                # The underlying authenticated principal must block inactive users.
                # This test factory deliberately uses a simplified injected principal.
                continue
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 403)

    def test_synthetic_font_override_never_operates_in_non_testing_app(self):
        self._upload(self.before)
        self._upload(self.after, photo("blue"))
        self.app.config["TESTING"] = False
        try:
            self.assertEqual(self._build().status_code, 400)
            self.assertEqual(self._counts()["cp_enc_versions"], 0)
        finally:
            self.app.config["TESTING"] = True

    def test_untrusted_zip_names_and_manifest_rejected(self):
        fake = io.BytesIO()
        with zipfile.ZipFile(fake, "w") as archive:
            archive.writestr("../escape.jpg", b"xx")
            archive.writestr("manifest.json", json.dumps({
                "spec": "AZ-CP-001", "scope": "internal", "slides": [{
                    "jpeg": "../escape.jpg", "jpeg_sha256": "0"*64,
                }],
            }))
        with self.assertRaises(ValueError):
            _version_manifest(fake.getvalue())

    def test_missing_scanner_dependency_rejected_before_registration(self):
        with self.assertRaises(ValueError):
            make_secure_blueprint(
                trusted_principal=lambda: (7, "az-baze"),
                open_private_case_db=self.open_db,
                existing_auth_db=self.auth_db, can_create_case=lambda: False,
                external_key_ring=lambda: self.ring, local_antivirus_scan=None,
                font_paths=lambda: ("missing.ttf", "missing-bold.ttf"),
            )


if __name__ == "__main__":
    unittest.main()
