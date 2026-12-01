"""Synthetic tests: clinical right never inherits admin and survives generic edits."""
import sqlite3
import unittest
from pathlib import Path

from clinical_presentations.rights_management import (
    CLINICAL_CREATE_PERMISSION, CLINICAL_PERMISSION_KEYS,
    ordinary_permissions_with_preserved_clinical, set_clinical_create_permission,
)


def make_db():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE users (
          id INTEGER PRIMARY KEY, email TEXT NOT NULL, active INTEGER NOT NULL,
          must_change_password INTEGER NOT NULL, is_admin INTEGER NOT NULL
        );
        CREATE TABLE permissions (
          user_id INTEGER NOT NULL REFERENCES users(id),
          section TEXT NOT NULL, PRIMARY KEY(user_id,section)
        );
        CREATE TABLE audit_log (
          id INTEGER PRIMARY KEY, actor_user_id INTEGER, action TEXT NOT NULL,
          target_user_id INTEGER, details TEXT, created_at TEXT NOT NULL
        );
        INSERT INTO users VALUES (1,'owner@example.test',1,0,1);
        INSERT INTO users VALUES (2,'admin@example.test',1,0,1);
        INSERT INTO users VALUES (3,'doctor@example.test',1,0,0);
        INSERT INTO users VALUES (4,'inactive@example.test',0,0,0);
        INSERT INTO permissions VALUES(3,'reports');
    """)
    return db


class ClinicalPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.params = dict(trusted_owner_email="owner@example.test",
                           actor_id=1, target_id=3)

    def tearDown(self):
        self.db.close()

    def stored(self, user_id=3):
        return {r[0] for r in self.db.execute(
            "SELECT section FROM permissions WHERE user_id=?", (user_id,)
        )}

    def test_explicit_owner_grant_revoke_and_noop_audit(self):
        self.assertNotIn(CLINICAL_CREATE_PERMISSION, self.stored())
        self.assertTrue(set_clinical_create_permission(
            self.db, **self.params, enabled=True))
        self.assertIn(CLINICAL_CREATE_PERMISSION, self.stored())
        self.assertFalse(set_clinical_create_permission(
            self.db, **self.params, enabled=True))
        self.assertTrue(set_clinical_create_permission(
            self.db, **self.params, enabled=False))
        self.assertFalse(set_clinical_create_permission(
            self.db, **self.params, enabled=False))
        actions = [r[0] for r in self.db.execute("SELECT action FROM audit_log ORDER BY id")]
        self.assertEqual(actions, ["clinical_create_granted", "clinical_create_revoked"])

    def test_nonowner_admin_forged_form_and_inactive_target_denied(self):
        for actor in (2, 3):
            with self.assertRaises(PermissionError):
                set_clinical_create_permission(
                    self.db, trusted_owner_email="owner@example.test",
                    actor_id=actor, target_id=3, enabled=True)
        for owner_email in ("", "admin@example.test"):
            with self.assertRaises(PermissionError):
                set_clinical_create_permission(
                    self.db, trusted_owner_email=owner_email,
                    actor_id=2, target_id=3, enabled=True)
        with self.assertRaises(PermissionError):
            set_clinical_create_permission(
                self.db, trusted_owner_email="owner@example.test",
                actor_id=1, target_id=4, enabled=True)
        self.assertNotIn(CLINICAL_CREATE_PERMISSION, self.stored())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], 0)

    def test_password_change_required_owner_denied(self):
        self.db.execute("UPDATE users SET must_change_password=1 WHERE id=1")
        self.db.commit()
        with self.assertRaises(PermissionError):
            set_clinical_create_permission(self.db, **self.params, enabled=True)
        self.assertNotIn(CLINICAL_CREATE_PERMISSION, self.stored())

    def test_fake_enabled_values_and_target_ids_rejected(self):
        for enabled in (1, 0, "true", None):
            with self.assertRaises(ValueError):
                set_clinical_create_permission(self.db, **self.params, enabled=enabled)
        with self.assertRaises(ValueError):
            set_clinical_create_permission(
                self.db, trusted_owner_email="owner@example.test",
                actor_id=1, target_id=-3, enabled=True)
        self.assertNotIn(CLINICAL_CREATE_PERMISSION, self.stored())

    def test_generic_admin_edit_never_grants_or_revokes_clinical_right(self):
        normal = {"reports", "knowledge"}
        fake = normal | CLINICAL_PERMISSION_KEYS
        self.assertEqual(
            ordinary_permissions_with_preserved_clinical(fake, set()), normal,
        )
        self.assertTrue(set_clinical_create_permission(
            self.db, **self.params, enabled=True))
        proposed = ordinary_permissions_with_preserved_clinical(
            normal, self.stored())
        self.assertIn(CLINICAL_CREATE_PERMISSION, proposed)
        self.db.execute("DELETE FROM permissions WHERE user_id=3")
        self.db.executemany("INSERT INTO permissions VALUES(3,?)",
                            [(p,) for p in sorted(proposed)])
        self.db.commit()
        self.assertIn(CLINICAL_CREATE_PERMISSION, self.stored())

    def test_audit_and_right_changes_are_atomic(self):
        self.db.execute("""
            CREATE TRIGGER reject_right_audit
            BEFORE INSERT ON audit_log
            BEGIN SELECT RAISE(FAIL,'unavailable'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            set_clinical_create_permission(self.db, **self.params, enabled=True)
        self.assertNotIn(CLINICAL_CREATE_PERMISSION, self.stored())
        self.assertFalse(self.db.in_transaction)

    def test_source_has_no_unapproved_clinical_checkbox_or_route(self):
        app = (Path(__file__).resolve().parents[1] / "app.py").read_text(
            encoding="utf-8")
        self.assertIn("clinical_rights.CLINICAL_PERMISSION_KEYS", app)
        self.assertIn("ordinary_permissions_with_preserved_clinical", app)
        self.assertIn("allowed = set(SECTION_KEYS) - clinical_rights.CLINICAL_PERMISSION_KEYS", app)
        self.assertNotIn("app.register_blueprint(build_source_only_adapter", app)


if __name__ == "__main__":
    unittest.main()
