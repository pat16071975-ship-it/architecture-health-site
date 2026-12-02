"""Synthetic-only tests for read-only clinical release preflight."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from clinical_presentations import case_store, encrypted_store
from clinical_presentations.secure_install_preflight import inspect


class SecureInstallPreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        os.chmod(root, 0o700)
        self.root = root
        self.clinical = root / "clinical.db"
        self.auth = root.parent / (root.name + ".auth.db")
        self.addCleanup(lambda: self.auth.unlink(missing_ok=True))
        with sqlite3.connect(self.auth) as conn:
            conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        with sqlite3.connect(self.clinical) as conn:
            case_store.init_schema(conn)
            encrypted_store.init_schema(conn)
        os.chmod(self.auth, 0o600)
        os.chmod(self.clinical, 0o600)

    def verify(self, **kw):
        args = {"auth_path": self.auth, "clinical_path": self.clinical,
                "private_root": self.root}
        args.update(kw)
        return inspect(**args)

    def test_exact_private_encrypted_db_and_no_plaintext_pass(self):
        before = self.clinical.read_bytes()
        report = self.verify()
        self.assertEqual(report["encrypted_schema"], "PASS")
        self.assertEqual(report["read_only"], "PASS")
        self.assertEqual(report["key_and_AV"], "NOT_CHECKED_G1")
        self.assertEqual(before, self.clinical.read_bytes())

    def test_wide_access_permissions_fail_closed(self):
        os.chmod(self.clinical, 0o644)
        with self.assertRaisesRegex(RuntimeError, "STOP_ACL"):
            self.verify()
        os.chmod(self.clinical, 0o600)
        os.chmod(self.root, 0o755)
        with self.assertRaisesRegex(RuntimeError, "STOP_ACL"):
            self.verify()

    def test_symlink_hardlink_and_missing_path_fail_closed(self):
        symlink = self.root / "linked.db"
        try:
            symlink.symlink_to(self.clinical)
        except (OSError, NotImplementedError):
            self.skipTest("Filesystem does not support symlinks")
        with self.assertRaisesRegex(RuntimeError, "STOP_SYMLINK"):
            self.verify(clinical_path=symlink)
        with self.assertRaisesRegex(RuntimeError, "STOP_DB_ISOLATION"):
            self.verify(auth_path=self.clinical)
        outside = self.root.parent / (self.root.name + ".outside.db")
        try:
            os.link(self.clinical, outside)
            with self.assertRaisesRegex(RuntimeError, "STOP_DB_LOCATION"):
                self.verify(clinical_path=outside)
        finally:
            outside.unlink(missing_ok=True)
        with self.assertRaises(RuntimeError):
            self.verify(clinical_path=self.root / "not-found.db")

    def test_plaintext_legacy_case_media_makes_release_stop(self):
        with sqlite3.connect(self.clinical) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute(
                "INSERT INTO cp_cases(id,scope_key,case_code,doctor_label,exam_type,"
                "description,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)",
                ("synthetic", "az-baze", "TEST", "Synthetic", "functional",
                 "", 7, "2026-01-01"),
            )
            conn.execute(
                "INSERT INTO cp_stages(id,case_id,stage_date,stage_label,note,"
                "created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                ("stage", "synthetic", "2026-01-01", "", "", 7, "2026-01-01"),
            )
            conn.execute(
                "INSERT INTO cp_media(id,stage_id,slot_id,revision,mime_type,"
                "original_bytes,sha256,alignment_confirmed,uploaded_by,uploaded_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("x", "stage", "face_neutral", 1, "image/png", b"FAKE DATA",
                 "synthetic", 0, 7, "2026-01-01"),
            )
        with self.assertRaisesRegex(RuntimeError, "STOP_PLAINTEXT"):
            self.verify()
        self.assertEqual(self.clinical.is_file(), True)

    def test_mixed_auth_clinical_file_is_rejected(self):
        with sqlite3.connect(self.clinical) as conn:
            conn.execute("CREATE TABLE permissions (user_id INTEGER)")
        with self.assertRaisesRegex(RuntimeError, "STOP_SCHEMA"):
            self.verify()

    def test_missing_schema_stops_without_initialization(self):
        with sqlite3.connect(self.clinical) as conn:
            conn.execute("DROP TABLE cp_enc_versions")
        before = self.clinical.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "STOP_SCHEMA"):
            self.verify()
        self.assertEqual(before, self.clinical.read_bytes())


if __name__ == "__main__":
    unittest.main()
