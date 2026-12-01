"""AZ-CP-001 SOURCE-ONLY tests for the existing AZ BAZE auth adapter."""
import sqlite3
import tempfile
import os
import unittest

from flask import Flask, g

from clinical_presentations.case_store import init_schema
from clinical_presentations.integration import (
    SCOPE_KEY, GLOBAL_PERMISSION, _authenticated_user_id,
    build_source_only_adapter, explicit_create_permission,
)


class ExistingAZBazeAuthAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.auth_path = os.path.join(self.temp.name, "auth.sqlite")
        self.med_path = os.path.join(self.temp.name, "case.sqlite")
        with sqlite3.connect(self.auth_path) as db:
            db.executescript("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY, full_name TEXT NOT NULL,
                    active INTEGER NOT NULL, must_change_password INTEGER NOT NULL
                );
                CREATE TABLE permissions (
                    user_id INTEGER NOT NULL, section TEXT NOT NULL,
                    PRIMARY KEY (user_id, section)
                );
                INSERT INTO users VALUES (7, 'Врач тестовый', 1, 0);
                INSERT INTO users VALUES (8, 'Сотрудник просмотра', 1, 0);
                INSERT INTO users VALUES (9, 'Администратор без кейса', 1, 0);
                INSERT INTO users VALUES (10, 'Выключенный сотрудник', 0, 0);
                INSERT INTO users VALUES (11, 'Смена пароля', 1, 1);
            """)
        with sqlite3.connect(self.med_path) as db:
            init_schema(db)
        self.user = {"id": 7, "active": 1, "must_change_password": 0, "is_admin": 1}
        self.app = Flask(__name__, template_folder="../templates")
        self.app.config.update(TESTING=True, SECRET_KEY="synthetic-adapter-test")
        def existing_auth_db():
            if "mock_auth_db" not in g:
                g.mock_auth_db = sqlite3.connect(self.auth_path)
            return g.mock_auth_db
        @self.app.before_request
        def load_user():
            g.user = self.user
        @self.app.teardown_appcontext
        def close_auth(_err):
            db = g.pop("mock_auth_db", None)
            if db is not None:
                db.close()
        self.app.register_blueprint(build_source_only_adapter(
            existing_auth_db=existing_auth_db,
            open_private_case_db=lambda: sqlite3.connect(self.med_path),
            font_paths=lambda: ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        ))
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def _token(self):
        with self.client.session_transaction() as state:
            return state.get("_cp_csrf")

    def test_admin_without_explicit_permission_is_denied_case_creation(self):
        page = self.client.get("/clinical-presentations")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("Новый кейс".encode(), page.data)
        self.assertEqual(self.client.post("/clinical-presentations/cases", data={
            "csrf_token": self._token(),
            "case_code": "CASE_001", "doctor_label": "Врач",
        }).status_code, 403)

    def test_explicit_permission_enables_case_creation_but_is_not_case_acl(self):
        with sqlite3.connect(self.auth_path) as db:
            db.execute("INSERT INTO permissions VALUES (?,?)",
                       (7, GLOBAL_PERMISSION))
        self.assertEqual(self.client.get("/clinical-presentations").status_code, 200)
        result = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": self._token(),
            "case_code": "CASE_001", "doctor_label": "Врач",
            "scope_key": "other-clinic", "actor_id": "999",
        })
        self.assertEqual(result.status_code, 303)
        with sqlite3.connect(self.med_path) as db:
            row = db.execute(
                "SELECT scope_key,created_by FROM cp_cases"
            ).fetchone()
        self.assertEqual(row, (SCOPE_KEY, 7))
        self.user = {"id": 8, "active": 1, "must_change_password": 0, "is_admin": 1}
        self.assertEqual(self.client.get(result.location).status_code, 404)

    def test_inactive_or_password_reset_user_has_no_clinical_access(self):
        for changed in (
            {"active": 0, "must_change_password": 0},
            {"active": 1, "must_change_password": 1},
        ):
            self.user = {"id": 7, "is_admin": 1, **changed}
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 403)

    def test_anonymous_or_malformed_identity_denied(self):
        for principal in (None, {}, {"id": "7", "active": 1,
                                    "must_change_password": 0}):
            self.user = principal
            self.assertEqual(self.client.get("/clinical-presentations").status_code, 403)

    def _create_case_for_acl(self):
        with sqlite3.connect(self.auth_path) as db:
            db.execute("INSERT OR IGNORE INTO permissions VALUES (?,?)",
                       (7, GLOBAL_PERMISSION))
        self.assertEqual(self.client.get("/clinical-presentations").status_code, 200)
        created = self.client.post("/clinical-presentations/cases", data={
            "csrf_token": self._token(),
            "case_code": "CASE_ACL", "doctor_label": "Врач тестовый",
        })
        self.assertEqual(created.status_code, 303)
        with sqlite3.connect(self.med_path) as db:
            return db.execute("SELECT id FROM cp_cases").fetchone()[0]

    def test_approved_case_card_manager_can_grant_and_revoke(self):
        case_id = self._create_case_for_acl()
        route = f"/clinical-presentations/cases/{case_id}/access"
        page = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Доступ к кейсу".encode(), page.data)
        self.assertIn("Сотрудник просмотра".encode(), page.data)
        self.assertIn("Выдать права".encode(), page.data)
        self.assertIn("Отозвать права".encode(), page.data)
        result = self.client.post(route, data={
            "csrf_token": self._token(), "recipient_id": "8",
            "capability": ["view", "edit"], "action": "grant",
        })
        self.assertEqual(result.status_code, 303)
        with sqlite3.connect(self.med_path) as db:
            granted = {row[0] for row in db.execute(
                "SELECT capability FROM cp_access WHERE case_id=? AND actor_id=8",
                (case_id,))}
        self.assertEqual(granted, {"view", "edit"})
        self.user = {"id": 8, "active": 1, "must_change_password": 0, "is_admin": 1}
        readonly = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(readonly.status_code, 200)
        self.assertNotIn("Доступ к кейсу".encode(), readonly.data)
        self.assertEqual(self.client.post(route, data={
            "csrf_token": self._token(), "recipient_id": "8",
            "capability": "manage", "action": "grant",
        }).status_code, 404)
        self.user = {"id": 7, "active": 1, "must_change_password": 0, "is_admin": 1}
        revoked = self.client.post(route, data={
            "csrf_token": self._token(), "recipient_id": "8",
            "capability": ["view", "edit"], "action": "revoke",
        })
        self.assertEqual(revoked.status_code, 303)
        with sqlite3.connect(self.med_path) as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM cp_access WHERE case_id=? AND actor_id=8",
                (case_id,)).fetchone()[0], 0)
        self.user = {"id": 8, "active": 1, "must_change_password": 0, "is_admin": 1}
        self.assertEqual(self.client.get(
            f"/clinical-presentations?case={case_id}").status_code, 404)

    def test_direct_post_csrf_last_manager_and_restricted_recipient(self):
        case_id = self._create_case_for_acl()
        route = f"/clinical-presentations/cases/{case_id}/access"
        before = self.client.get(f"/clinical-presentations?case={case_id}")
        self.assertEqual(before.status_code, 200)
        self.assertEqual(self.client.post(route, data={
            "recipient_id": "8", "capability": "view", "action": "grant",
        }).status_code, 403)
        self.assertEqual(self.client.post(route, data={
            "csrf_token": self._token(), "recipient_id": "7",
            "capability": "manage", "action": "revoke",
        }).status_code, 404)
        for inactive in ("10", "11", "999"):
            with self.subTest(recipient=inactive):
                self.assertEqual(self.client.post(route, data={
                    "csrf_token": self._token(), "recipient_id": inactive,
                    "capability": "view", "action": "grant",
                }).status_code, 404)
        for forged in ("oops", "-1", "0"):
            with self.subTest(recipient=forged):
                self.assertIn(self.client.post(route, data={
                    "csrf_token": self._token(), "recipient_id": forged,
                    "capability": "view", "action": "grant",
                }).status_code, (400, 404))
        with sqlite3.connect(self.med_path) as db:
            rows = db.execute(
                "SELECT actor_id,capability FROM cp_access WHERE case_id=?",
                (case_id,)).fetchall()
        self.assertEqual(len(rows), 4)
        self.assertEqual({row[0] for row in rows}, {7})

    def test_explicit_permission_is_not_implicit_admin_grant(self):
        with sqlite3.connect(self.auth_path) as db:
            self.assertFalse(explicit_create_permission(db, 7))
            db.execute("INSERT INTO permissions VALUES (?,?)", (7, "reports"))
            db.execute("INSERT INTO permissions VALUES (?,?)",
                       (8, GLOBAL_PERMISSION))
            self.assertFalse(explicit_create_permission(db, 7))
            self.assertTrue(explicit_create_permission(db, 8))
            self.assertFalse(explicit_create_permission(db, 0))


if __name__ == "__main__":
    unittest.main()
