"""Synthetic only failure-injection acceptance for AZ-CP-008 guarded installer."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import az_cp008_installer as install


class SyntheticInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='az-cp008-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.lab = Path(self.temp.name)
        self.lab.chmod(0o700)
        (self.lab / '.azcp008-synthetic-lab').write_text(install.MARKER, encoding='utf-8')
        for name in ('source', 'target', 'state'):
            (self.lab / name).mkdir(mode=0o700)
        self.source = self.lab / 'source'
        self.target = self.lab / 'target'
        self.state = self.lab / 'state'
        self.new = {
            'app.py': b'\n# AZCP8 synthetic-only app v2\n',
            'server.py': b'\n# AZCP8 synthetic-only WSGI server v2\n',
            'clinical_presentations/secure_web.py': b'\n# synthetic encrypted-only API v2\n',
        }
        self.legacy = {
            'app.py': b'\n# ORIGINAL app, retained after rollback\n',
            'server.py': b'\n# ORIGINAL server, retained after rollback\n',
        }
        for path, data in self.new.items():
            file = self.source / path
            file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            file.write_bytes(data)
        for path, data in self.legacy.items():
            file = self.target / path
            file.write_bytes(data)
            file.chmod(0o644 if path == 'app.py' else 0o640)
        (self.target / 'neighbor.txt').write_text('UNRELATED BIZ DATA; MUST STAY', encoding='utf-8')
        (self.lab / 'auth.db').write_bytes(b'SYNTHETIC AUTH IMMUTABLE')
        (self.lab / 'private.db').write_bytes(b'SYNTHETIC CLINICAL DB IMMUTABLE')
        self.manifest = {
            'schema': install.SCHEMA,
            'source_head': '1' * 40, 'source_tree': '2' * 40,
            'runtime': [{'path': path, 'blob': install.blob(raw), 'bytes': len(raw)}
                        for path, raw in sorted(self.new.items())],
        }
        self.rewrite_manifest()
        self.manifest_obj = install.load_manifest(self.lab / 'manifest.json')

    def rewrite_manifest(self):
        (self.lab / 'manifest.json').write_bytes(install.encoded(self.manifest))

    def call(self, mode, **kwargs):
        manifest = install.load_manifest(self.lab / 'manifest.json')
        source, target, state = install.lab_paths(self.lab)
        if mode == 'preflight':
            return install.preflight(manifest, self.lab, source, target, state)
        if mode == 'plan':
            return install.make_plan(manifest, self.lab, source, target, state)
        if mode == 'apply':
            return install.apply(manifest, self.lab, source, target, state, **kwargs)
        if mode == 'verify':
            return install.verify(manifest, self.lab, source, target, state)
        if mode == 'rollback':
            return install.rollback(manifest, self.lab, source, target, state)
        raise AssertionError('unsupported mode')

    def assert_no_touch_outside(self):
        self.assertEqual((self.target / 'neighbor.txt').read_text(encoding='utf-8'),
                         'UNRELATED BIZ DATA; MUST STAY')
        self.assertEqual((self.lab / 'auth.db').read_bytes(), b'SYNTHETIC AUTH IMMUTABLE')
        self.assertEqual((self.lab / 'private.db').read_bytes(), b'SYNTHETIC CLINICAL DB IMMUTABLE')

    def target_modes(self):
        return {name: (stat.S_IMODE((self.target / name).stat().st_mode)
                       if (self.target / name).exists() else None)
                for name in self.new}

    def target_bytes(self):
        return {name: ((self.target / name).read_bytes()
                       if (self.target / name).exists() else None)
                for name in self.new}

    def test_preflight_is_fully_read_only(self):
        before = sorted((str(p.relative_to(self.lab)), p.read_bytes())
                        for p in self.lab.rglob('*') if p.is_file())
        result = self.call('preflight')
        after = sorted((str(p.relative_to(self.lab)), p.read_bytes())
                       for p in self.lab.rglob('*') if p.is_file())
        self.assertEqual(result['app.py'], install.blob(self.legacy['app.py']))
        self.assertIsNone(result['clinical_presentations/secure_web.py'])
        self.assertEqual(before, after)
        self.assert_no_touch_outside()

    def test_end_to_end_plan_apply_verify_rollback(self):
        plan = self.call('plan')
        self.assertEqual(len(plan['targets']), 3)
        receipt = self.call('apply')
        self.assertEqual(receipt['count'], 3)
        self.assertEqual(receipt['private_db_writes'], 'NONE')
        self.assertEqual(receipt['physical_site'], 'NOT_LIVE')
        self.assertEqual(self.call('verify')['receipt_sha256'], receipt['receipt_sha256'])
        for path, data in self.new.items():
            self.assertEqual((self.target / path).read_bytes(), data)
        roll = self.call('rollback')
        self.assertEqual(roll['restored'], 3)
        for path, data in self.legacy.items():
            self.assertEqual((self.target / path).read_bytes(), data)
        self.assertFalse((self.target / 'clinical_presentations/secure_web.py').exists())
        self.assert_no_touch_outside()

    def test_apply_requires_matching_baseline_no_writes(self):
        self.call('plan')
        changed = b'SOMEONE ELSE MODIFIED APP'
        (self.target / 'app.py').write_bytes(changed)
        with self.assertRaisesRegex(install.Stop, 'TARGET_CHANGED'):
            self.call('apply')
        self.assertEqual((self.target / 'app.py').read_bytes(), changed)
        self.assertFalse((self.state / 'backup').exists())
        self.assert_no_touch_outside()

    def test_source_manifest_drift_fails_before_backup(self):
        self.call('plan')
        (self.source / 'server.py').write_bytes(b'NEVER INSTALL ME')
        with self.assertRaisesRegex(install.Stop, 'SOURCE_BLOB'):
            self.call('apply')
        self.assertFalse((self.state / 'backup').exists())
        self.assertEqual((self.target / 'server.py').read_bytes(), self.legacy['server.py'])

    def test_interruption_after_partial_apply_is_rollback_recoverable(self):
        self.call('plan')
        with self.assertRaisesRegex(install.Stop, 'SYNTHETIC_INTERRUPTION'):
            self.call('apply', fault_after=2)
        self.assertTrue((self.state / 'pending.json').is_file())
        self.assertFalse((self.state / 'applied.json').exists())
        with self.assertRaisesRegex(install.Stop, 'INCOMPLETE_APPLY'):
            self.call('preflight')
        receipt = self.call('rollback')
        self.assertEqual(receipt['private_db_writes'], 'NONE')
        self.assertFalse((self.state / 'pending.json').exists())
        for path, data in self.legacy.items():
            self.assertEqual((self.target / path).read_bytes(), data)
        self.assertFalse((self.target / 'clinical_presentations/secure_web.py').exists())
        self.assert_no_touch_outside()

    def test_rollback_refuses_foreign_target_change_without_writes(self):
        self.call('plan')
        self.call('apply')
        (self.target / 'app.py').write_bytes(b'FOREIGN NEW LIVE WRITES')
        before_server = (self.target / 'server.py').read_bytes()
        with self.assertRaisesRegex(install.Stop, 'FOREIGN_TARGET_CHANGE'):
            self.call('rollback')
        self.assertEqual((self.target / 'server.py').read_bytes(), before_server)
        self.assertEqual((self.target / 'app.py').read_bytes(), b'FOREIGN NEW LIVE WRITES')
        self.assertFalse((self.state / 'rolled_back.json').exists())

    def test_backup_tamper_refuses_rollback_before_writes(self):
        self.call('plan')
        self.call('apply')
        (self.state / 'backup/app.py').write_bytes(b'POISONED BACKUP')
        before = {p: (self.target / p).read_bytes() for p in self.new}
        with self.assertRaisesRegex(install.Stop, 'BACKUP_TAMPERED'):
            self.call('rollback')
        self.assertEqual(before, {p: (self.target / p).read_bytes() for p in self.new})

    def test_untrusted_or_missing_lab_marker_stops(self):
        (self.lab / '.azcp008-synthetic-lab').unlink()
        with self.assertRaisesRegex(install.Stop, 'SYNTHETIC_MARKER'):
            self.call('plan')
        self.assertFalse((self.state / 'plan.json').exists())

    def test_world_readable_lab_fails_closed(self):
        self.lab.chmod(0o755)
        with self.assertRaisesRegex(install.Stop, 'SYNTHETIC_ACL'):
            install.lab_paths(self.lab)

    def test_symlink_and_hardlink_targets_are_rejected(self):
        other = self.lab / 'neighbor.bin'
        other.write_bytes(b'IMMUTABLE OUTSIDE TARGET')
        (self.target / 'app.py').unlink()
        try:
            (self.target / 'app.py').symlink_to(other)
        except OSError:
            self.skipTest('Host symlink unavailable')
        with self.assertRaisesRegex(install.Stop, 'SYMLINK'):
            self.call('preflight')
        (self.target / 'app.py').unlink()
        os.link(other, self.target / 'app.py')
        with self.assertRaisesRegex(install.Stop, 'FILE_IDENTITY'):
            self.call('preflight')
        self.assertEqual(other.read_bytes(), b'IMMUTABLE OUTSIDE TARGET')

    def test_manifest_paths_reject_unsafe_and_old_plaintext_files(self):
        for bad in ('../etc/passwd', 'clinical_presentations/../../app.py',
                    'clinical_presentations/web.py',
                    'clinical_presentations/offline_workbench.html',
                    'clinical_presentations/test_private.py',
                    '/tmp/foo.py', 'server.py/../app.py', 'templates/.env'):
            with self.subTest(path=bad):
                self.assertRaises(install.Stop, install.valid_relative, bad)

    def test_only_exact_requirements_file_is_allowed(self):
        self.assertEqual(str(install.valid_relative('requirements.txt')), 'requirements.txt')
        for bad in ('other.txt', 'requirements-dev.txt',
                    'clinical_presentations/requirements.txt',
                    'templates/requirements.txt', 'requirements.txt/child.py'):
            with self.subTest(path=bad):
                self.assertRaises(install.Stop, install.valid_relative, bad)

    def test_plan_digest_and_manifest_change_are_detected(self):
        self.call('plan')
        plan_file = self.state / 'plan.json'
        plan = json.loads(plan_file.read_bytes())
        plan['baseline']['app.py'] = '8' * 40
        plan_file.write_bytes(install.encoded(plan))
        with self.assertRaisesRegex(install.Stop, 'PLAN_TAMPERED'):
            self.call('apply')
        self.assertFalse((self.state / 'backup').exists())

    def test_manifest_modified_after_plan_is_stop(self):
        self.call('plan')
        self.manifest['status'] = 'UNAUTHORIZED MODIFICATION'
        self.rewrite_manifest()
        with self.assertRaisesRegex(install.Stop, 'MANIFEST_CHANGED'):
            self.call('apply')

    def test_double_apply_and_double_rollback_are_refused(self):
        self.call('plan')
        self.call('apply')
        with self.assertRaisesRegex(install.Stop, 'ALREADY_APPLIED'):
            self.call('apply')
        self.call('rollback')
        with self.assertRaisesRegex(install.Stop, 'ALREADY_ROLLED_BACK'):
            self.call('rollback')

    def test_physical_apply_without_synthetic_lab_is_not_authorized(self):
        stream = io.StringIO()
        with redirect_stdout(stream):
            result = install.main(['--mode', 'apply'])
        self.assertEqual(result, 2)
        msg = json.loads(stream.getvalue())
        self.assertEqual(msg['reason'], 'STOP_PRODUCTION_MODE_NOT_AUTHORIZED')
        self.assertFalse(msg['physical_host_touched'])

    def test_cli_synthetic_cycle_receipts_and_no_publication(self):
        for mode in ('preflight','plan','apply','verify','rollback'):
            stream = io.StringIO()
            with redirect_stdout(stream):
                status = install.main(['--mode', mode, '--synthetic-lab', str(self.lab)])
            self.assertEqual(status, 0, mode)
            response = json.loads(stream.getvalue())
            self.assertEqual(response['status'], 'PASS')
            self.assertTrue(response['source_only'])
            self.assertFalse(response['physical_host_touched'])
        self.assert_no_touch_outside()

    def test_source_check_read_only_verifies_blobs(self):
        stream = io.StringIO()
        with redirect_stdout(stream):
            result = install.main(['--mode','source-check', '--manifest',
                                   str(self.lab / 'manifest.json'), '--source-root',str(self.source)])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(stream.getvalue())['count'], 3)
        (self.source / 'app.py').write_bytes(b'MODIFIED')
        stream = io.StringIO()
        with redirect_stdout(stream):
            result = install.main(['--mode','source-check', '--manifest',
                                   str(self.lab / 'manifest.json'), '--source-root',str(self.source)])
        self.assertEqual(result, 2)
        self.assertIn('STOP_SOURCE_BLOB_MISMATCH', stream.getvalue())

    def test_no_database_access_or_sql_migration(self):
        self.call('plan')
        with patch.object(install, 'sqlite3', create=True, side_effect=AssertionError('SQL forbidden')):
            self.call('apply')
            self.call('verify')
            self.call('rollback')
        self.assert_no_touch_outside()

    def test_rollback_restores_original_distinct_permission_bits(self):
        self.assertEqual(self.target_modes(), {
            'app.py': 0o644, 'server.py': 0o640,
            'clinical_presentations/secure_web.py': None,
        })
        plan = self.call('plan')
        self.assertEqual(plan['baseline_modes'], self.target_modes())
        self.call('apply')
        self.assertEqual(set(self.target_modes().values()), {0o600})
        self.call('verify')
        self.call('rollback')
        self.assertEqual(self.target_modes(), plan['baseline_modes'])
        self.assertEqual(self.target_bytes(), {
            'app.py': self.legacy['app.py'], 'server.py': self.legacy['server.py'],
            'clinical_presentations/secure_web.py': None,
        })
        self.assert_no_touch_outside()

    def test_interrupted_rollback_restores_original_modes_and_data(self):
        original_modes = self.target_modes()
        self.call('plan')
        with self.assertRaisesRegex(install.Stop, 'SYNTHETIC_INTERRUPTION'):
            self.call('apply', fault_after=2)
        self.call('rollback')
        self.assertEqual(self.target_modes(), original_modes)
        self.assertEqual(self.target_bytes()['app.py'], self.legacy['app.py'])
        self.assertEqual(self.target_bytes()['server.py'], self.legacy['server.py'])
        self.assert_no_touch_outside()

    def test_applied_receipt_semantics_rehashed_are_refused_without_writes(self):
        self.call('plan')
        self.call('apply')
        receipt_file = self.state / 'applied.json'
        original = receipt_file.read_bytes()
        untouched = self.target_bytes(), self.target_modes()
        mutations = (
            ('schema', 'INVALID_SCHEMA'),
            ('count', 999),
            ('count', True),
            ('activation', 'PRODUCTION'),
            ('private_db_writes', 'YES'),
            ('physical_site', 'LIVE'),
            ('plan_sha256', 'f' * 64),
            ('targets', {'app.py': '0' * 40}),
            ('unknown_field', True),
        )
        for field, value in mutations:
            with self.subTest(field=field, value=str(value)[:20]):
                changed = json.loads(original)
                changed[field] = value
                unsigned = {k: v for k, v in changed.items()
                            if k != 'receipt_sha256'}
                changed['receipt_sha256'] = install.sha256(install.encoded(unsigned))
                receipt_file.write_bytes(install.encoded(changed))
                with self.assertRaisesRegex(install.Stop, 'APPLIED_RECEIPT_TAMPERED'):
                    self.call('verify')
                with self.assertRaisesRegex(install.Stop, 'APPLIED_RECEIPT_TAMPERED'):
                    self.call('rollback')
                self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
                self.assertFalse((self.state / 'rolled_back.json').exists())
                receipt_file.write_bytes(original)
        self.call('verify')
        self.call('rollback')
        self.assert_no_touch_outside()

    def test_pending_marker_corruption_and_rehashed_semantics_stop_rollback(self):
        self.call('plan')
        with self.assertRaisesRegex(install.Stop, 'SYNTHETIC_INTERRUPTION'):
            self.call('apply', fault_after=2)
        pending = self.state / 'pending.json'
        original = pending.read_bytes()
        untouched = self.target_bytes(), self.target_modes()
        pending.write_bytes(b'{this-is-not-json')
        with self.assertRaisesRegex(install.Stop, 'PENDING_RECEIPT_TAMPERED'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        changed = json.loads(original)
        changed['plan_sha256'] = '0' * 64
        changed['receipt_sha256'] = install.sha256(install.encoded({
            k: v for k, v in changed.items() if k != 'receipt_sha256'
        }))
        pending.write_bytes(install.encoded(changed))
        with self.assertRaisesRegex(install.Stop, 'PENDING_RECEIPT_TAMPERED'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        pending.write_bytes(original)
        self.call('rollback')
        self.assertEqual(self.target_modes()['app.py'], 0o644)
        self.assertEqual(self.target_modes()['server.py'], 0o640)
        self.assert_no_touch_outside()

    def test_rolled_back_receipt_rehashed_tamper_never_means_complete(self):
        self.call('plan')
        self.call('apply')
        self.call('rollback')
        path = self.state / 'rolled_back.json'
        original = path.read_bytes()
        untouched = self.target_bytes(), self.target_modes()
        changed = json.loads(original)
        changed['restored'] = 1
        changed['receipt_sha256'] = install.sha256(install.encoded({
            k: v for k, v in changed.items() if k != 'receipt_sha256'
        }))
        path.write_bytes(install.encoded(changed))
        with self.assertRaisesRegex(install.Stop, 'ROLLBACK_RECEIPT_TAMPERED'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        path.write_bytes(original)
        with self.assertRaisesRegex(install.Stop, 'ALREADY_ROLLED_BACK'):
            self.call('rollback')
        self.assert_no_touch_outside()

    def test_plan_rehashed_content_and_mode_tamper_refused_before_backup(self):
        original_modes = self.target_modes()
        self.call('plan')
        path = self.state / 'plan.json'
        original = path.read_bytes()
        for field, value in (
            ('schema', 'BAD_SCHEMA'),
            ('targets', {'app.py': '0' * 40}),
            ('baseline_modes', {'app.py': False}),
            ('extra_field', True),
        ):
            with self.subTest(field=field):
                changed = json.loads(original)
                if field in ('targets', 'baseline_modes'):
                    changed[field].update(value)
                else:
                    changed[field] = value
                changed['plan_sha256'] = install.sha256(install.encoded({
                    k: v for k, v in changed.items() if k != 'plan_sha256'
                }))
                path.write_bytes(install.encoded(changed))
                with self.assertRaisesRegex(install.Stop, 'PLAN_TAMPERED'):
                    self.call('apply')
                self.assertFalse((self.state / 'backup').exists())
                self.assertEqual(self.target_modes(), original_modes)
                path.write_bytes(original)
        self.call('apply')
        self.call('rollback')
        self.assert_no_touch_outside()

    def test_rollback_rejects_foreign_mode_change_without_any_write(self):
        self.call('plan')
        self.call('apply')
        app = self.target / 'app.py'
        app.chmod(0o644)
        untouched = self.target_bytes(), self.target_modes()
        with self.assertRaisesRegex(install.Stop, 'FOREIGN_TARGET_CHANGE'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        self.assertFalse((self.state / 'rolled_back.json').exists())
        app.chmod(0o600)
        self.call('rollback')
        self.assertEqual(self.target_modes()['app.py'], 0o644)
        self.assert_no_touch_outside()

    def test_backup_mode_and_hardlink_tamper_refused_before_any_restore(self):
        self.call('plan')
        self.call('apply')
        backup = self.state / 'backup/app.py'
        untouched = self.target_bytes(), self.target_modes()
        backup.chmod(0o644)
        with self.assertRaisesRegex(install.Stop, 'BACKUP_TAMPERED'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        backup.chmod(0o600)
        linked = self.lab / 'synthetic-linked-backup'
        os.link(backup, linked)
        with self.assertRaisesRegex(install.Stop, 'BACKUP_TAMPERED'):
            self.call('rollback')
        self.assertEqual((self.target_bytes(), self.target_modes()), untouched)
        linked.unlink()
        self.call('rollback')
        self.assert_no_touch_outside()

    def test_valid_pending_and_applied_receipts_survive_interruption_window(self):
        plan = self.call('plan')
        self.call('apply')
        pending = install.sealed_receipt(install.pending_fields(plan))
        (self.state / 'pending.json').write_bytes(install.encoded(pending))
        with self.assertRaisesRegex(install.Stop, 'INCOMPLETE_APPLY'):
            self.call('verify')
        self.call('rollback')
        self.assertFalse((self.state / 'pending.json').exists())
        self.assertEqual(self.target_modes()['app.py'], 0o644)
        self.assert_no_touch_outside()




if __name__ == '__main__':
    unittest.main(verbosity=2)
