"""AZ-CP-002 synthetic secure AZ BAZE adapter authentication tests."""
import io
import os
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask, g
from PIL import Image

from clinical_presentations import case_store, encrypted_store
from clinical_presentations.secure_integration import build_secure_source_only_adapter


class SecureIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.med = os.path.join(self.temp.name, "private.db")
        self.auth = os.path.join(self.temp.name, "auth.db")
        with sqlite3.connect(self.med) as clinical:
            case_store.init_schema(clinical)
            encrypted_store.init_schema(clinical)
        source_patch = patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": self.med})
        source_patch.start()
        self.addCleanup(source_patch.stop)
        with sqlite3.connect(self.auth) as db:
            db.executescript("""
                CREATE TABLE users(
                    id INTEGER PRIMARY KEY,
                    active INTEGER NOT NULL,
                    must_change_password INTEGER NOT NULL,
                    full_name TEXT NOT NULL
                );
                CREATE TABLE permissions(user_id INTEGER,section TEXT,
                    PRIMARY KEY(user_id,section));
                INSERT INTO users VALUES(7,1,0,'Clinician');
                INSERT INTO users VALUES(8,1,0,'System administrator');
                INSERT INTO users VALUES(9,0,0,'Inactive');
                INSERT INTO users VALUES(10,1,1,'Must change password');
                INSERT INTO permissions VALUES(7,'clinical_presentations_create');
            """)
        self.actor = 7
        self.payload = {}
        self.ring = encrypted_store.SecretKeyRing(
            write_key_id="synthetic", keys={"synthetic": bytes(range(32))},
        )
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(TESTING=True, SECRET_KEY="synthetic-local-adapter")
        @self.app.before_request
        def trusted_user():
            if self.actor is None:
                g.user = None
                return
            with sqlite3.connect(self.auth) as db:
                db.row_factory = sqlite3.Row
                g.user = db.execute(
                    "SELECT * FROM users WHERE id=?", (self.actor,),
                ).fetchone()
        @self.app.teardown_appcontext
        def cleanup(_error):
            auth = g.pop("_trusted_auth", None)
            if auth is not None:
                auth.close()
        def auth_connection():
            if "_trusted_auth" not in g:
                g._trusted_auth = sqlite3.connect(self.auth)
            return g._trusted_auth
        self.app.register_blueprint(build_secure_source_only_adapter(
            existing_auth_db=auth_connection,
            open_private_case_db=lambda: sqlite3.connect(self.med),
            encryption_keyring=lambda: self.ring,
            local_antivirus_scan=lambda payload, mime: True,  # synthetic only
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        ))
        self.client = self.app.test_client()

    def csrf(self):
        response = self.client.get("/clinical-presentations")
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"',
                         response.data).group(1).decode()

    def test_explicit_authenticated_creator_and_trusted_scope(self):
        token = self.csrf()
        result = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": token,
            "case_code": "CASE_201", "doctor_label": "Synthetic",
            "actor_id": "8", "scope_key": "other", "is_admin": "1",
        })
        self.assertEqual(result.status_code, 303)
        with sqlite3.connect(self.med) as clinical:
            case_row = clinical.execute(
                "SELECT scope_key,created_by FROM cp_cases"
            ).fetchone()
        self.assertEqual(case_row, ("az-baze", 7))

    def test_system_admin_without_explicit_permission_is_denied(self):
        token = self.csrf()
        self.actor = 8
        self.assertEqual(self.client.post(
            "/clinical-presentations/cases", data={
                "csrf_token": token, "case_code": "FORGED",
                "doctor_label": "X",
                "clinical_presentations_create": "1",
            }).status_code, 403)
        with sqlite3.connect(self.med) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cp_cases").fetchone()[0], 0)

    def test_user_disabled_password_reset_required_and_unauthenticated_denied(self):
        self.csrf()
        for actor in (None, 9, 10):
            with self.subTest(actor=actor):
                self.actor = actor
                self.assertEqual(self.client.get("/clinical-presentations").status_code, 403)

    def test_http_and_account_acl_must_be_same_physical_database(self):
        token = self.csrf()
        with patch.dict(os.environ, {
            "AZBAZE_CLINICAL_CASE_DB": self.auth
        }):
            page = self.client.get("/clinical-presentations")
            self.assertEqual(page.status_code, 503)
            self.assertNotIn(b"users", page.data.lower())
            rejected = self.client.post("/clinical-presentations/cases", data={
                "csrf_token": token, "case_code": "FORGED",
                "doctor_label": "X",
            })
            self.assertEqual(rejected.status_code, 503)
        self.assertEqual(self.client.get("/clinical-presentations").status_code, 200)
        with sqlite3.connect(self.med) as clinical:
            self.assertEqual(clinical.execute(
                "SELECT COUNT(*) FROM cp_cases"
            ).fetchone()[0], 0)

    def test_symlinked_parent_directory_is_rejected_without_writes(self):
        token = self.csrf()
        alias = os.path.join(self.temp.name, "alias")
        try:
            os.symlink(self.temp.name, alias, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlinks are unavailable")
        via_parent_link = os.path.join(alias, "private.db")
        self.assertFalse(os.path.islink(via_parent_link))
        self.assertTrue(os.path.samefile(via_parent_link, self.med))
        with sqlite3.connect(self.med) as clinical:
            before = list(clinical.iterdump())
        with patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": via_parent_link}):
            denied = self.client.get("/clinical-presentations")
            self.assertEqual(denied.status_code, 503)
            self.assertEqual(denied.headers["Cache-Control"], "no-store, private")
            rejected = self.client.post("/clinical-presentations/cases", data={
                "csrf_token": token,
                "case_code": "UNTRUSTED", "doctor_label": "X",
            })
            self.assertEqual(rejected.status_code, 503)
        with sqlite3.connect(self.med) as clinical:
            self.assertEqual(list(clinical.iterdump()), before)
        self.assertEqual(self.client.get("/clinical-presentations").status_code, 200)

    def test_no_shared_storage_with_authentication_database(self):
        token = self.csrf()
        with sqlite3.connect(self.auth) as auth:
            self.assertEqual(auth.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name='cp_cases'"
            ).fetchone()[0], 0)
        self.assertEqual(self.client.post("/clinical-presentations/cases",
                                          data={"csrf_token": token, "case_code": "TEST",
                                                "doctor_label": "X"}).status_code, 303)
        with sqlite3.connect(self.auth) as auth:
            self.assertEqual(auth.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name='cp_cases'"
            ).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
