"""Synthetic-only tests for longitudinal clinical cases. No patient data."""
import hashlib
import io
import sqlite3
import unittest

from PIL import Image

from clinical_presentations import case_store as store


def photo(color):
    im = Image.new("RGB", (240, 280), color)
    mem = io.BytesIO()
    im.save(mem, "PNG")
    return mem.getvalue()


class CaseStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        store.init_schema(self.db)
        self.case = store.create_case(
            self.db, scope_key="clinic-a", case_code="CASE_100",
            doctor_label="Врач тестовый", actor_id=101,
        )
        self.old = store.add_stage(self.db, case_id=self.case, scope_key="clinic-a",
                                   actor_id=101, stage_date="2026-01-01")
        self.new = store.add_stage(self.db, case_id=self.case, scope_key="clinic-a",
                                   actor_id=101, stage_date="2026-10-01")

    def tearDown(self):
        self.db.close()

    def upload(self, stage_id, contents, *, actor_id=101, case_id=None,
               scope_key="clinic-a", slot="face_neutral"):
        return store.add_photo(
            self.db, case_id=case_id or self.case, scope_key=scope_key,
            actor_id=actor_id, stage_id=stage_id, slot_id=slot,
            original=contents, mime_type="image/png",
        )

    def test_case_type_and_stage_notes_from_approved_spec(self):
        cid = store.create_case(
            self.db, scope_key="clinic-a", case_code="CASE_300",
            doctor_label="Врач тестовый", actor_id=101,
            exam_type="timeline", description="Синтетическое описание",
        )
        sid = store.add_stage(
            self.db, case_id=cid, scope_key="clinic-a", actor_id=101,
            stage_date="2026-03-01", stage_label="Этап 1",
            note="Только синтетические данные",
        )
        row = self.db.execute(
            "SELECT exam_type,description FROM cp_cases WHERE id=?", (cid,)
        ).fetchone()
        self.assertEqual(row, ("timeline", "Синтетическое описание"))
        stage = self.db.execute(
            "SELECT stage_label,note FROM cp_stages WHERE id=?", (sid,)
        ).fetchone()
        self.assertEqual(stage, ("Этап 1", "Только синтетические данные"))
        with self.assertRaises(ValueError):
            store.create_case(
                self.db, scope_key="clinic-a", case_code="CASE_301",
                doctor_label="Врач", actor_id=101, exam_type="unknown",
            )

    def test_create_case_grants_creator_not_unrelated_user(self):
        self.assertEqual(len(store.list_cases(self.db, scope_key="clinic-a", actor_id=101)), 1)
        self.assertEqual(store.list_cases(self.db, scope_key="clinic-a", actor_id=202), [])
        with self.assertRaises(PermissionError):
            store.get_timeline(self.db, case_id=self.case, scope_key="clinic-a", actor_id=202)

    def test_scope_is_server_validated_and_not_cross_clinic(self):
        for action in [
            lambda: store.get_timeline(self.db, case_id=self.case, scope_key="clinic-b", actor_id=101),
            lambda: self.upload(self.old, photo("red"), scope_key="clinic-b"),
            lambda: store.grant(self.db, case_id=self.case, scope_key="clinic-b",
                                actor_id=101, recipient_id=202, capabilities=("view",)),
        ]:
            with self.assertRaises(PermissionError):
                action()
        self.assertEqual(len(store.get_timeline(self.db, case_id=self.case,
                                                scope_key="clinic-a", actor_id=101)), 2)

    def test_grant_read_only_does_not_allow_upload_or_export(self):
        store.grant(self.db, case_id=self.case, scope_key="clinic-a",
                    actor_id=101, recipient_id=202, capabilities=("view",))
        self.assertEqual(len(store.get_timeline(self.db, case_id=self.case,
                                                scope_key="clinic-a", actor_id=202)), 2)
        with self.assertRaises(PermissionError):
            self.upload(self.old, photo("red"), actor_id=202)
        with self.assertRaises(PermissionError):
            store.render_version(self.db, case_id=self.case, scope_key="clinic-a",
                                 actor_id=202, date_a="2026-01-01", date_b="2026-10-01",
                                 regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
                                 test_font=True)

    def test_ungranted_user_cannot_grant_self_permissions(self):
        with self.assertRaises(PermissionError):
            store.grant(self.db, case_id=self.case, scope_key="clinic-a",
                        actor_id=202, recipient_id=202, capabilities=("manage",))

    def test_cross_case_stage_rejected_and_no_orphan_write(self):
        second = store.create_case(self.db, scope_key="clinic-a", case_code="CASE_200",
                                   doctor_label="Врач тестовый", actor_id=101)
        before = self.db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0]
        with self.assertRaises(PermissionError):
            self.upload(self.old, photo("blue"), case_id=second)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0], before)

    def test_dozagruzka_preserves_originals_and_latest_selection(self):
        first = photo("red")
        next_image = photo("green")
        self.upload(self.old, first)
        asset_id1, revision1 = self.upload(self.new, photo("blue"))
        asset_id2, revision2 = self.upload(self.new, next_image)
        self.assertNotEqual(asset_id1, asset_id2)
        self.assertEqual((revision1, revision2), (1, 2))
        originals = self.db.execute("SELECT original_bytes FROM cp_media "
                                    "WHERE stage_id=? ORDER BY revision", (self.new,)).fetchall()
        self.assertEqual([x[0] for x in originals], [photo("blue"), next_image])
        latest = store.latest_photos(
            self.db, case_id=self.case, scope_key="clinic-a", actor_id=101,
            dates=("2026-01-01", "2026-10-01"))
        self.assertEqual([a.original for a in latest], [first, next_image])

    def test_export_is_immutable_and_old_version_readable_after_new_upload(self):
        self.upload(self.old, photo("red"))
        self.upload(self.new, photo("blue"))
        opts = dict(case_id=self.case, scope_key="clinic-a", actor_id=101,
                    date_a="2026-01-01", date_b="2026-10-01",
                    regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
                    test_font=True)
        version_id1, n1 = store.render_version(self.db, **opts)
        snapshot1 = store.get_version(self.db, case_id=self.case,
                                      scope_key="clinic-a", actor_id=101,
                                      version_id=version_id1)
        self.upload(self.new, photo("green"))
        version_id2, n2 = store.render_version(self.db, **opts)
        snapshot2 = store.get_version(self.db, case_id=self.case,
                                      scope_key="clinic-a", actor_id=101,
                                      version_id=version_id2)
        self.assertEqual((n1, n2), (1, 2))
        self.assertNotEqual(hashlib.sha256(snapshot1).digest(), hashlib.sha256(snapshot2).digest())
        self.assertEqual(store.get_version(self.db, case_id=self.case,
                                           scope_key="clinic-a", actor_id=101,
                                           version_id=version_id1), snapshot1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0], 3)

    def test_reversed_or_equal_dates_rejected_without_export_events(self):
        self.upload(self.old, photo("red"))
        self.upload(self.new, photo("blue"))
        initial_versions = self.db.execute(
            "SELECT COUNT(*) FROM cp_versions").fetchone()[0]
        initial_events = self.db.execute(
            "SELECT COUNT(*) FROM cp_audit").fetchone()[0]
        for date_a, date_b in (
            ("2026-10-01", "2026-01-01"),
            ("2026-01-01", "2026-01-01"),
        ):
            with self.subTest(date_a=date_a, date_b=date_b):
                with self.assertRaisesRegex(ValueError, "strictly chronological"):
                    store.render_version(
                        self.db, case_id=self.case, scope_key="clinic-a",
                        actor_id=101, date_a=date_a, date_b=date_b,
                        regular_font="DejaVuSans.ttf",
                        bold_font="DejaVuSans-Bold.ttf", test_font=True)
                with self.assertRaisesRegex(ValueError, "strictly chronological"):
                    store.latest_photos(
                        self.db, case_id=self.case, scope_key="clinic-a",
                        actor_id=101, dates=(date_a, date_b))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_versions").fetchone()[0], initial_versions)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_audit").fetchone()[0], initial_events)

    def test_original_sha_mismatch_blocks_render_even_when_image_decodes(self):
        before = photo("red")
        after = photo("blue")
        self.upload(self.old, before)
        self.upload(self.new, after)
        opts = dict(
            case_id=self.case, scope_key="clinic-a", actor_id=101,
            date_a="2026-01-01", date_b="2026-10-01",
            regular_font="DejaVuSans.ttf", bold_font="DejaVuSans-Bold.ttf",
            test_font=True)
        version_id, version = store.render_version(self.db, **opts)
        snapshot = store.get_version(
            self.db, case_id=self.case, scope_key="clinic-a",
            actor_id=101, version_id=version_id)
        # Simulate storage bitrot or unauthorized replacement by a valid PNG.
        # Deliberately keep the original SHA unchanged.
        self.db.execute(
            "UPDATE cp_media SET original_bytes=? WHERE stage_id=? AND slot_id=?",
            (photo("green"), self.new, "face_neutral"))
        self.db.commit()
        original_sha = self.db.execute(
            "SELECT sha256 FROM cp_media WHERE stage_id=? AND slot_id=?",
            (self.new, "face_neutral")).fetchone()[0]
        self.assertEqual(original_sha, hashlib.sha256(after).hexdigest())
        before_db = "\n".join(self.db.iterdump())
        with self.assertRaisesRegex(RuntimeError, "integrity mismatch"):
            store.latest_photos(
                self.db, case_id=self.case, scope_key="clinic-a",
                actor_id=101, dates=("2026-01-01", "2026-10-01"))
        with self.assertRaisesRegex(RuntimeError, "integrity mismatch"):
            store.render_version(self.db, **opts)
        self.assertEqual("\n".join(self.db.iterdump()), before_db)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_versions").fetchone()[0], 1)
        self.assertEqual(store.get_version(
            self.db, case_id=self.case, scope_key="clinic-a",
            actor_id=101, version_id=version_id), snapshot)

    def test_stored_sha_mismatch_blocks_earlier_date_and_new_version(self):
        self.upload(self.old, photo("red"))
        self.upload(self.new, photo("blue"))
        self.db.execute(
            "UPDATE cp_media SET sha256=? WHERE stage_id=? AND slot_id=?",
            ("0" * 64, self.old, "face_neutral"))
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "integrity mismatch"):
            store.render_version(
                self.db, case_id=self.case, scope_key="clinic-a",
                actor_id=101, date_a="2026-01-01", date_b="2026-10-01",
                regular_font="DejaVuSans.ttf",
                bold_font="DejaVuSans-Bold.ttf", test_font=True)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM cp_versions").fetchone()[0], 0)

    def test_invalid_images_rejected_without_writes(self):
        bad = [b"", b"not an image", b"\x89PNG\r\n\x1a\ncorrupt"]
        for data in bad:
            with self.assertRaises(ValueError):
                self.upload(self.old, data)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_media").fetchone()[0], 0)

    def test_duplicate_stage_is_rejected_without_losing_previous_stage(self):
        with self.assertRaises(sqlite3.IntegrityError):
            store.add_stage(self.db, case_id=self.case, scope_key="clinic-a",
                            actor_id=101, stage_date="2026-01-01")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_stages").fetchone()[0], 2)

    def test_no_export_or_source_records_for_unauthorized_reader(self):
        self.upload(self.old, photo("red"))
        with self.assertRaises(PermissionError):
            store.latest_photos(self.db, case_id=self.case, scope_key="clinic-a",
                                actor_id=999, dates=("2026-01-01", "2026-10-01"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM cp_versions").fetchone()[0], 0)

    def test_date_and_case_code_validation(self):
        with self.assertRaises(ValueError):
            store.add_stage(self.db, case_id=self.case, scope_key="clinic-a",
                            actor_id=101, stage_date="2026-02-31")
        with self.assertRaises(ValueError):
            store.create_case(self.db, scope_key="clinic-a", case_code="../patient",
                              doctor_label="test", actor_id=101)

    def test_every_sensitive_write_is_audited(self):
        self.upload(self.old, photo("red"))
        audit = [r[0] for r in self.db.execute("SELECT action FROM cp_audit "
                                             "WHERE case_id=? ORDER BY id", (self.case,))]
        self.assertEqual(audit, ["case.created", "stage.created", "stage.created", "photo.added"])


if __name__ == "__main__":
    unittest.main()
