"""AZ-CP-001 synthetic tests for encrypted at-rest clinical media.

No patient identifiers or clinical photographs, external keys, or network use.
"""
import hashlib
import io
import sqlite3
import unittest

from PIL import Image

from clinical_presentations import case_store
from clinical_presentations.encrypted_store import (
    SecretKeyRing, add_original, init_schema, read_original,
    read_secure_version, render_secure_version, verify_case_recovery,
    MAX_CASE_BYTES,
)


def picture(color):
    im = Image.new("RGB", (240, 280), color)
    stream = io.BytesIO()
    im.save(stream, format="PNG")
    return stream.getvalue()


class EncryptedCaseTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        case_store.init_schema(self.db)
        init_schema(self.db)
        self.ring = SecretKeyRing(
            write_key_id="key-v1", keys={"key-v1": bytes(range(32))},
        )
        self.case = case_store.create_case(
            self.db, scope_key="az-baze", actor_id=11,
            case_code="CASE_100", doctor_label="Врач тестовый",
        )
        self.before = case_store.add_stage(
            self.db, case_id=self.case, scope_key="az-baze",
            actor_id=11, stage_date="2026-01-01",
        )
        self.after = case_store.add_stage(
            self.db, case_id=self.case, scope_key="az-baze",
            actor_id=11, stage_date="2026-11-01",
        )

    def tearDown(self):
        self.db.close()

    def upload(self, stage_id, raw, *, actor=11, case_id=None,
               scope="az-baze", slot="face_neutral"):
        return add_original(
            self.db, self.ring, case_id=case_id or self.case,
            scope_key=scope, actor_id=actor, stage_id=stage_id,
            slot_id=slot, original=raw, mime_type="image/png",
            local_antivirus_scan=lambda payload, mime: True,  # synthetic stub only
        )

    def render(self, **kw):
        opts = dict(
            case_id=self.case, scope_key="az-baze", actor_id=11,
            date_a="2026-01-01", date_b="2026-11-01",
            regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
            test_font=True,
        )
        opts.update(kw)
        return render_secure_version(self.db, self.ring, **opts)

    def test_auth_database_mixing_is_refused_even_when_payload_is_encrypted(self):
        with sqlite3.connect(":memory:") as misplaced:
            misplaced.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
            with self.assertRaisesRegex(RuntimeError, "separate private database"):
                init_schema(misplaced)
        self.db.execute("CREATE TABLE permissions(user_id INTEGER,section TEXT)")
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "separate private database"):
            self.upload(self.before, picture("red"))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)

    def test_missing_or_rejecting_antivirus_fail_closed(self):
        raw = picture("red")
        common = dict(
            case_id=self.case, scope_key="az-baze", actor_id=11,
            stage_id=self.before, slot_id="face_neutral",
            original=raw, mime_type="image/png",
        )
        with self.assertRaisesRegex(RuntimeError, "scanner is required"):
            add_original(self.db, self.ring, **common)
        for scanner in (lambda payload, mime: False,
                        lambda payload, mime: None):
            with self.assertRaises(PermissionError):
                add_original(self.db, self.ring, **common,
                             local_antivirus_scan=scanner)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)
        self.assertFalse(self.db.in_transaction)

    def test_ciphertext_never_contains_plain_png_and_original_is_exact(self):
        original = picture("red")
        oid, rev = self.upload(self.before, original)
        self.assertEqual(rev, 1)
        encrypted, nonce, sha = self.db.execute(
            "SELECT ciphertext,nonce,sha256 FROM cp_enc_originals WHERE id=?",
            (oid,),
        ).fetchone()
        self.assertNotEqual(encrypted, original)
        self.assertFalse(encrypted.startswith(b"\x89PNG"))
        self.assertNotIn(original, encrypted)
        self.assertEqual(len(nonce), 12)
        self.assertEqual(sha, hashlib.sha256(original).hexdigest())
        self.assertEqual(read_original(
            self.db, self.ring, case_id=self.case, scope_key="az-baze",
            actor_id=11, object_id=oid), original)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_audit "
                                         "WHERE action='encrypted_original.read'").fetchone()[0], 1)

    def test_immutable_encrypted_zip_versions_survive_later_therapy(self):
        self.upload(self.before, picture("red"))
        self.upload(self.after, picture("blue"))
        version1 = self.render()
        zip1 = read_secure_version(
            self.db, self.ring, case_id=self.case, scope_key="az-baze",
            actor_id=11, version_id=version1.version_id)
        self.assertEqual(zip1[:2], b"PK")
        self.upload(self.after, picture("green"))
        version2 = self.render()
        zip2 = read_secure_version(
            self.db, self.ring, case_id=self.case, scope_key="az-baze",
            actor_id=11, version_id=version2.version_id)
        self.assertEqual((version1.number, version2.number), (1, 2))
        self.assertNotEqual(hashlib.sha256(zip1).digest(), hashlib.sha256(zip2).digest())
        self.assertEqual(
            read_secure_version(self.db, self.ring, case_id=self.case,
                                scope_key="az-baze", actor_id=11,
                                version_id=version1.version_id), zip1,
        )
        ciphertext = self.db.execute(
            "SELECT ciphertext FROM cp_enc_versions WHERE id=?",
            (version1.version_id,),
        ).fetchone()[0]
        self.assertFalse(ciphertext.startswith(b"PK"))
        self.assertNotIn(zip1, ciphertext)
        self.assertEqual(verify_case_recovery(
            self.db, self.ring, case_id=self.case, scope_key="az-baze",
            actor_id=11), {"originals": 3, "versions": 2, "verified": True})

    def test_fail_closed_corrupted_ciphertext_and_sha_without_version(self):
        first_id, _ = self.upload(self.before, picture("red"))
        self.upload(self.after, picture("blue"))
        self.db.execute(
            "UPDATE cp_enc_originals SET ciphertext=? WHERE id=?",
            (b"tampered but nonempty", first_id),
        )
        self.db.commit()
        original_events = self.db.execute(
            "SELECT COUNT(*) FROM cp_audit").fetchone()[0]
        with self.assertRaisesRegex(RuntimeError, "integrity failure"):
            self.render()
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_versions").fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_audit").fetchone()[0], original_events)

    def test_metadata_swap_and_stored_sha_tampering_fail(self):
        first_id, _ = self.upload(self.before, picture("red"))
        self.upload(self.after, picture("blue"))
        self.db.execute(
            "UPDATE cp_enc_originals SET sha256=? WHERE id=?",
            ("0" * 64, first_id),
        )
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "integrity failure"):
            read_original(self.db, self.ring, case_id=self.case,
                          scope_key="az-baze", actor_id=11, object_id=first_id)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_audit WHERE action='encrypted_original.read'"
        ).fetchone()[0], 0)

    def test_cross_case_cross_scope_and_ungranted_user_have_no_plaintext(self):
        oid, _ = self.upload(self.before, picture("red"))
        other = case_store.create_case(
            self.db, scope_key="az-baze", actor_id=11,
            case_code="CASE_200", doctor_label="Врач тестовый",
        )
        requests = (
            dict(case_id=other, scope_key="az-baze", actor_id=11),
            dict(case_id=self.case, scope_key="other", actor_id=11),
            dict(case_id=self.case, scope_key="az-baze", actor_id=12),
        )
        for params in requests:
            with self.subTest(params=params):
                with self.assertRaises(PermissionError):
                    read_original(self.db, self.ring, object_id=oid, **params)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_audit WHERE action='encrypted_original.read'"
        ).fetchone()[0], 0)

    def test_case_quota_rollback_and_invalid_image_do_not_write(self):
        original = picture("red")
        with self.assertRaises(ValueError):
            self.upload(self.before, b"garbage")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)
        # Force quota exceedance without having to allocate hundreds of MB.
        import unittest.mock as mock
        with mock.patch("clinical_presentations.encrypted_store.MAX_CASE_BYTES", len(original) - 1):
            with self.assertRaisesRegex(ValueError, "quota"):
                self.upload(self.before, original)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_originals").fetchone()[0], 0)

    def test_invalid_key_and_rotation_are_not_silent(self):
        original = picture("red")
        oid, _ = self.upload(self.before, original)
        with self.assertRaises(ValueError):
            SecretKeyRing(write_key_id="k", keys={"k": b"short"})
        with self.assertRaises(RuntimeError):
            read_original(
                self.db, SecretKeyRing(write_key_id="new",
                    keys={"new": bytes(range(32, 64))}),
                case_id=self.case, scope_key="az-baze",
                actor_id=11, object_id=oid,
            )
        rotated = SecretKeyRing(
            write_key_id="key-v2",
            keys={"key-v1": bytes(range(32)), "key-v2": bytes(range(32, 64))},
        )
        self.assertEqual(read_original(
            self.db, rotated, case_id=self.case, scope_key="az-baze",
            actor_id=11, object_id=oid), original)
        # New version uses the new key; old object stays exactly as encrypted.
        original_v1 = self.db.execute(
            "SELECT ciphertext FROM cp_enc_originals WHERE id=?", (oid,)
        ).fetchone()[0]
        self.ring = rotated
        self.upload(self.after, picture("blue"))
        self.assertEqual(self.db.execute(
            "SELECT key_id FROM cp_enc_originals WHERE stage_id=?", (self.after,)
        ).fetchone()[0], "key-v2")
        self.assertEqual(self.db.execute(
            "SELECT ciphertext FROM cp_enc_originals WHERE id=?", (oid,)
        ).fetchone()[0], original_v1)

    def test_reversed_date_export_rejected_without_writes(self):
        self.upload(self.before, picture("red"))
        self.upload(self.after, picture("blue"))
        count = self.db.execute("SELECT COUNT(*) FROM cp_audit").fetchone()[0]
        for date_a, date_b in (
            ("2026-11-01", "2026-01-01"),
            ("2026-01-01", "2026-01-01"),
        ):
            with self.assertRaisesRegex(ValueError, "strictly earlier"):
                self.render(date_a=date_a, date_b=date_b)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_enc_versions").fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_audit").fetchone()[0], count)

    def test_backup_restore_with_ciphertext_and_external_key_only(self):
        oid, _ = self.upload(self.before, picture("red"))
        self.upload(self.after, picture("blue"))
        version = self.render()
        with sqlite3.connect(":memory:") as restored:
            self.db.backup(restored)
            self.assertEqual(verify_case_recovery(
                restored, self.ring, case_id=self.case,
                scope_key="az-baze", actor_id=11),
                {"originals": 2, "versions": 1, "verified": True})
            self.assertEqual(read_original(
                restored, self.ring, case_id=self.case, scope_key="az-baze",
                actor_id=11, object_id=oid), picture("red"))
            self.assertTrue(read_secure_version(
                restored, self.ring, case_id=self.case, scope_key="az-baze",
                actor_id=11, version_id=version.version_id).startswith(b"PK"))
        self.assertFalse(self.db.in_transaction)

    def test_restore_with_wrong_key_fails_closed(self):
        self.upload(self.before, picture("red"))
        with sqlite3.connect(":memory:") as restored:
            self.db.backup(restored)
            bad = SecretKeyRing(
                write_key_id="key-v1", keys={"key-v1": bytes(range(32, 64))},
            )
            with self.assertRaisesRegex(RuntimeError, "integrity failure"):
                verify_case_recovery(
                    restored, bad, case_id=self.case,
                    scope_key="az-baze", actor_id=11)

    def test_original_revision_append_only(self):
        one, a = self.upload(self.before, picture("red"))
        two, b = self.upload(self.before, picture("green"))
        self.assertEqual((a, b), (1, 2))
        self.assertNotEqual(one, two)
        self.assertEqual(read_original(
            self.db, self.ring, case_id=self.case,
            scope_key="az-baze", actor_id=11, object_id=one),
            picture("red"))
        self.assertEqual(read_original(
            self.db, self.ring, case_id=self.case,
            scope_key="az-baze", actor_id=11, object_id=two),
            picture("green"))


if __name__ == "__main__":
    unittest.main()
