"""AZ-CP-006 synthetic tests of protected AZ BAZE registration and menu.

No network, source media, real keys, site server, production database or G1.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from flask import Flask, g, request
from werkzeug.exceptions import HTTPException

from clinical_presentations import case_store, encrypted_store
from clinical_presentations.site_mount import (
    MODE_ENV, PHOTO_REQUEST_LIMIT, PROVIDER_CONTRACT,
    configure_clinical_site, inject_home_clinical_link,
)

ROOT = Path(__file__).resolve().parents[1]


class SiteMountTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.med = os.path.join(tmp.name, "clinical.db")
        self.auth = os.path.join(tmp.name, "auth.db")
        with sqlite3.connect(self.med) as connection:
            case_store.init_schema(connection)
            encrypted_store.init_schema(connection)
        with sqlite3.connect(self.auth) as connection:
            connection.executescript("""
                CREATE TABLE users(id INTEGER PRIMARY KEY,active INTEGER,
                                   must_change_password INTEGER,full_name TEXT);
                CREATE TABLE permissions(user_id INTEGER,section TEXT,
                                         PRIMARY KEY(user_id,section));
                INSERT INTO users VALUES(7,1,0,'Synthetic Clinician');
                INSERT INTO users VALUES(8,1,0,'Synthetic Admin');
                INSERT INTO users VALUES(9,0,0,'Disabled');
                INSERT INTO permissions VALUES(7,'clinical_presentations_create');
            """)
        patcher = patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": self.med})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(SECRET_KEY="synthetic-site-only", TESTING=True,
                               MAX_CONTENT_LENGTH=2 * 1024 * 1024)
        self.actor = 7

        @self.app.before_request
        def set_trusted_user():
            if self.actor is None:
                g.user = None
                return
            with sqlite3.connect(self.auth) as conn:
                conn.row_factory = sqlite3.Row
                g.user = conn.execute("SELECT * FROM users WHERE id=?",
                                      (self.actor,)).fetchone()

        @self.app.teardown_appcontext
        def close_auth(_):
            conn = g.pop("_test_auth", None)
            if conn is not None:
                conn.close()

        def auth_db():
            if "_test_auth" not in g:
                g._test_auth = sqlite3.connect(self.auth)
            return g._test_auth

        self.auth_db = auth_db
        self.ring = encrypted_store.SecretKeyRing(
            write_key_id="synthetic-v1",
            keys={"synthetic-v1": bytes(range(32))},
        )
        self.private = SimpleNamespace(
            AZCP_PROVIDER_CONTRACT=PROVIDER_CONTRACT,
            open_private_case_db=lambda: sqlite3.connect(self.med),
            encryption_keyring=lambda: self.ring,
            local_antivirus_scan=lambda _raw, _mime: True,  # fake synthetic only
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        )

    def enabled(self, provider=None):
        value = self.private if provider is None else provider
        return configure_clinical_site(
            self.app, self.auth_db,
            settings={MODE_ENV: "protected",
                      "AZBAZE_CLINICAL_CASE_DB": self.med},
            load_provider=lambda: value,
        )

    def test_disabled_default_does_not_mount_import_or_read_private_media(self):
        def wrong_provider():
            self.fail("Provider should not be imported with disabled site")
        self.assertFalse(configure_clinical_site(
            self.app, self.auth_db, settings={}, load_provider=wrong_provider))
        self.assertFalse(self.app.extensions.get("az_cp_protected_mounted", False))
        self.assertFalse(any("/clinical-presentations" in str(rule)
                             for rule in self.app.url_map.iter_rules()))
        self.assertEqual(self.app.config["MAX_CONTENT_LENGTH"], 2 * 1024 * 1024)

    def test_unknown_mode_missing_provider_and_malformed_contract_are_stop(self):
        with self.assertRaises(RuntimeError):
            configure_clinical_site(self.app, self.auth_db,
                                    settings={MODE_ENV: "yes"})
        with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
            configure_clinical_site(
                self.app, self.auth_db,
                settings={MODE_ENV: "protected",
                          "AZBAZE_CLINICAL_CASE_DB": self.med},
                load_provider=lambda: (_ for _ in ()).throw(ImportError()),
            )
        wrong = SimpleNamespace(**vars(self.private))
        wrong.AZCP_PROVIDER_CONTRACT = "invalid"
        with self.assertRaises(RuntimeError):
            self.enabled(wrong)
        self.assertFalse(self.app.extensions.get("az_cp_protected_mounted", False))
        self.assertFalse(any("/clinical-presentations" in str(rule)
                             for rule in self.app.url_map.iter_rules()))

    def test_missing_clinical_path_fails_before_provider_or_routes(self):
        invoked = []
        with self.assertRaisesRegex(RuntimeError, "database configuration"):
            configure_clinical_site(
                self.app, self.auth_db, settings={MODE_ENV: "protected"},
                load_provider=lambda: invoked.append(1),
            )
        self.assertEqual(invoked, [])

    def test_authenticated_clinical_page_creates_no_unapproved_bypass(self):
        self.assertTrue(self.enabled())
        client = self.app.test_client()
        self.actor = None
        self.assertEqual(client.get("/clinical-presentations").status_code, 403)
        self.actor = 9
        self.assertEqual(client.get("/clinical-presentations").status_code, 403)
        self.actor = 7
        r = client.get("/clinical-presentations")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Клинические презентации".encode(), r.data)
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.actor = 8
        self.assertEqual(client.get("/clinical-presentations").status_code, 200)
        import re
        token = re.search(rb'name="csrf_token" value="([^"]+)"',
                          client.get("/clinical-presentations").data).group(1).decode()
        # A system administrator without the explicit clinical right cannot
        # forge it through request params or the global admin bit.
        r = client.post("/clinical-presentations/cases", data={
            "csrf_token": token, "case_code": "FORGED",
            "doctor_label": "Synthetic", "is_admin": "1",
            "clinical_presentations_create": "1",
        })
        self.assertEqual(r.status_code, 403)
        with sqlite3.connect(self.med) as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM cp_cases").fetchone()[0], 0)

    def test_photo_size_override_only_on_authorized_blueprint_upload(self):
        self.enabled()
        self.assertEqual(self.app.config["MAX_CONTENT_LENGTH"], 2 * 1024 * 1024)
        with self.app.test_request_context(
                "/clinical-presentations/cases/case_01/photos", method="POST"):
            try:
                self.app.preprocess_request()
            except HTTPException:
                pass  # CSRF and content-length checks still apply.
            self.assertEqual(request.max_content_length, PHOTO_REQUEST_LIMIT)
        with self.app.test_request_context(
                "/clinical-presentations/cases", method="POST"):
            try:
                self.app.preprocess_request()
            except HTTPException:
                pass
            self.assertEqual(request.max_content_length, 128 * 1024)
        with self.app.test_request_context(
                "/uploads/", method="POST"):
            self.assertEqual(request.max_content_length, 2 * 1024 * 1024)

    def test_link_requires_mounted_secure_endpoint_and_explicit_access(self):
        page = '<html><body><nav><a href="/reports/">Отчёты</a></nav></body></html>'
        for mounted, allowed in ((False, False), (False, True), (True, False)):
            self.assertEqual(inject_home_clinical_link(
                page, mounted=mounted, can_access=allowed), page)
        linked = inject_home_clinical_link(
            page, mounted=True, can_access=True)
        self.assertIn('href="/clinical-presentations"', linked)
        self.assertEqual(linked.count('id="az-clinical-menu"'), 1)
        self.assertEqual(inject_home_clinical_link(
            linked, mounted=True, can_access=True), linked)

    def test_real_app_and_server_have_gated_integration_hooks(self):
        app_source = (ROOT / "app.py").read_text(encoding="utf-8")
        server_source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('app.extensions.get("az_cp_protected_mounted")', app_source)
        self.assertIn("explicit_permissions(g.user", app_source)
        self.assertIn("has_protected_clinical_case_access", app_source)
        self.assertIn("configure_clinical_site(app, app_core.db)", server_source)
        self.assertNotIn("offline_workbench.html", server_source)
        self.assertNotIn("register_blueprint(build_source_only_adapter", server_source)
        self.assertNotIn("clinical_presentations.web", server_source)


if __name__ == "__main__":
    unittest.main()
