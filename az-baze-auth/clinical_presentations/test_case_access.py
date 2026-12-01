"""Synthetic-only case grant/revoke security regression tests."""
import sqlite3
import unittest

from clinical_presentations import case_store
from clinical_presentations.case_access import change_case_access


class ClinicalCaseACLTests(unittest.TestCase):
    def setUp(self):
        self.private = sqlite3.connect(":memory:")
        case_store.init_schema(self.private)
        self.auth = sqlite3.connect(":memory:")
        self.auth.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY, active INTEGER NOT NULL,
                must_change_password INTEGER NOT NULL, is_admin INTEGER NOT NULL
            );
            INSERT INTO users VALUES(11,1,0,0);
            INSERT INTO users VALUES(12,1,0,0);
            INSERT INTO users VALUES(13,1,0,1);
            INSERT INTO users VALUES(14,0,0,0);
            INSERT INTO users VALUES(15,1,1,0);
        """)
        self.cid = case_store.create_case(
            self.private, scope_key="az-baze",
            case_code="CASE_100", doctor_label="Врач тестовый", actor_id=11,
        )

    def tearDown(self):
        self.private.close()
        self.auth.close()

    def change(self, *, actor=11, recipient=12, caps=("view",), enable=True,
               case_id=None, scope="az-baze"):
        return change_case_access(
            self.private, self.auth, case_id=case_id or self.cid,
            scope_key=scope, actor_id=actor, recipient_id=recipient,
            capabilities=caps, enabled=enable,
        )

    def granted(self, recipient):
        return {r[0] for r in self.private.execute(
            "SELECT capability FROM cp_access WHERE case_id=? AND actor_id=?",
            (self.cid, recipient),
        )}

    def test_auth_and_private_database_aliases_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "must be separate"):
            change_case_access(
                self.private, self.private, case_id=self.cid,
                scope_key="az-baze", actor_id=11, recipient_id=12,
                capabilities=("view",), enabled=True,
            )
        self.private.execute("CREATE TABLE permissions(user_id INTEGER,section TEXT)")
        self.private.commit()
        with self.assertRaisesRegex(RuntimeError, "must be separate"):
            self.change()
        self.assertEqual(self.granted(12), set())

    def test_explicit_grant_revoke_and_noop_is_audited_once(self):
        self.assertTrue(self.change())
        self.assertFalse(self.change())
        self.assertEqual(self.granted(12), {"view"})
        self.assertTrue(self.change(enable=False))
        self.assertFalse(self.change(enable=False))
        self.assertEqual(self.granted(12), set())
        actions = [r[0] for r in self.private.execute(
            "SELECT action FROM cp_audit WHERE action LIKE 'case_acl.%' ORDER BY id")]
        self.assertEqual(actions, ["case_acl.grant", "case_acl.revoke"])

    def test_system_admin_without_case_manage_cannot_grant(self):
        with self.assertRaises(PermissionError):
            self.change(actor=13)
        self.assertEqual(self.granted(12), set())

    def test_inactive_unknown_and_password_reset_recipients_denied(self):
        for recipient in (14, 15, 99):
            with self.assertRaises(PermissionError):
                self.change(recipient=recipient)
        self.assertEqual(self.granted(14), set())

    def test_cross_case_or_scope_forgery_denied(self):
        another = case_store.create_case(
            self.private, scope_key="az-baze", actor_id=13,
            case_code="CASE_200", doctor_label="Врач тестовый",
        )
        with self.assertRaises(PermissionError):
            self.change(case_id=another)
        with self.assertRaises(PermissionError):
            self.change(scope="other-tenant")
        self.assertEqual(self.granted(12), set())

    def test_last_manager_cannot_be_removed_even_by_self(self):
        with self.assertRaisesRegex(PermissionError, "last case manager"):
            self.change(recipient=11, caps=("manage",), enable=False)
        self.assertTrue(self.change(caps=("manage",)))
        self.assertTrue(self.change(recipient=11, caps=("manage",), enable=False))
        with self.assertRaisesRegex(PermissionError, "last case manager"):
            self.change(actor=12, recipient=12, caps=("manage",), enable=False)
        self.assertIn("manage", self.granted(12))

    def test_self_grant_and_type_forgery_denied(self):
        with self.assertRaises(PermissionError):
            self.change(recipient=11, caps=("view",))
        for cap in (("view", "view"), ("unknown",), ()):
            with self.assertRaises(ValueError):
                self.change(caps=cap)
        with self.assertRaises(ValueError):
            self.change(enable=1)
        self.assertEqual(self.granted(12), set())

    def test_revocation_removes_direct_view_authorization(self):
        self.change()
        case_store._require(self.private, self.cid, "az-baze", 12, "view")
        self.change(enable=False)
        with self.assertRaises(PermissionError):
            case_store._require(self.private, self.cid, "az-baze", 12, "view")
        self.assertEqual(self.private.execute(
            "SELECT COUNT(*) FROM cp_audit WHERE action='case_acl.revoke'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
