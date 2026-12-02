#!/usr/bin/env python3
"""AZ-CP-008 SOURCE-ONLY guarded install simulator.

No production deployment is implemented or authorized. Source-check reads an
immutable checked-out source package. Other modes require a marked, private,
synthetic laboratory under the host temporary directory. They never touch an
AZ BAZE service, real configuration, key, database, network, or nginx.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import tempfile

SCHEMA = 'AZCP008_SOURCE_MANIFEST_V1'
MARKER = 'AZCP008_SYNTHETIC_FIXTURE_V1\n'
MAX_FILE_SIZE = 2 * 1024 * 1024
FORBIDDEN = {'web.py', 'offline_workbench.html', 'build_offline_workbench.py',
             'draft_30slide_renderer.py', 'synthetic_demo_30slides.py'}


class Stop(RuntimeError):
    """A fail-closed gate; no Python backtrace or secret value is printed."""


def encoded(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def valid_relative(relative):
    if not isinstance(relative, str) or not relative or '\\' in relative or ':' in relative:
        raise Stop('STOP_MANIFEST_PATH')
    p = PurePosixPath(relative)
    if (p.is_absolute() or str(p) != relative or
            any(part in ('', '.', '..') for part in relative.split('/')) or
            relative.startswith('.') or any(part.startswith('.') for part in p.parts)):
        raise Stop('STOP_MANIFEST_PATH')
    # The single pinned dependency file belongs to this release overlay.
    # No other .txt, configuration or package-install action is allowed.
    if relative == 'requirements.txt':
        return p
    if relative not in ('app.py', 'server.py') and not relative.startswith(
            ('clinical_presentations/', 'templates/')):
        raise Stop('STOP_MANIFEST_SCOPE')
    if (p.name in FORBIDDEN or p.name.startswith('test_') or
            relative.endswith(('.md', '.txt', '.pyc')) or '__pycache__' in p.parts):
        raise Stop('STOP_MANIFEST_SCOPE')
    return p


def load_manifest(path):
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        raise Stop('STOP_MANIFEST_INVALID') from None
    if (data.get('schema') != SCHEMA or
            not isinstance(data.get('source_head'), str) or
            not isinstance(data.get('source_tree'), str) or
            not all(len(data[key]) == 40 and all(c in '0123456789abcdef' for c in data[key])
                    for key in ('source_head', 'source_tree')) or
            not isinstance(data.get('runtime'), list) or not data['runtime']):
        raise Stop('STOP_MANIFEST_SCHEMA')
    seen = set()
    for item in data['runtime']:
        if set(item) != {'path', 'blob', 'bytes'}:
            raise Stop('STOP_MANIFEST_SCHEMA')
        p = valid_relative(item['path'])
        if str(p) in seen:
            raise Stop('STOP_MANIFEST_DUPLICATE')
        seen.add(str(p))
        digest = item['blob']
        if (not isinstance(digest, str) or len(digest) != 40 or
                any(c not in '0123456789abcdef' for c in digest)):
            raise Stop('STOP_MANIFEST_SHA')
        if type(item['bytes']) is not int or not 0 < item['bytes'] <= MAX_FILE_SIZE:
            raise Stop('STOP_MANIFEST_SIZE')
    return data


def check_no_symlink(path):
    """Check every existing component. Missing leaves are allowed for installs."""
    if not path.is_absolute():
        raise Stop('STOP_PATH_RELATIVE')
    for component in (path, *path.parents):
        try:
            st = component.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise Stop('STOP_PATH_INSPECTION') from None
        if stat.S_ISLNK(st.st_mode):
            raise Stop('STOP_SYMLINK')


def safe_read(root, relative):
    target = root.joinpath(*valid_relative(relative).parts)
    check_no_symlink(target)
    if not target.is_file():
        return None
    stat_before = target.stat()
    if stat_before.st_nlink != 1 or stat_before.st_size > MAX_FILE_SIZE:
        raise Stop('STOP_FILE_IDENTITY')
    raw = target.read_bytes()
    stat_after = target.stat()
    if (stat_before.st_dev, stat_before.st_ino, stat_before.st_size,
        stat_before.st_mtime_ns) != (stat_after.st_dev, stat_after.st_ino,
                                   stat_after.st_size, stat_after.st_mtime_ns):
        raise Stop('STOP_FILE_CHANGED_DURING_READ')
    return raw


def take_modes(manifest, root):
    """Preserve exact initial POSIX file permissions for rollback."""
    modes = {}
    for item in manifest['runtime']:
        name = item['path']
        data = safe_read(root, name)
        file = root.joinpath(*PurePosixPath(name).parts)
        if data is None:
            if file.exists():
                raise Stop('STOP_FILE_IDENTITY')
            modes[name] = None
        else:
            mode = stat.S_IMODE(file.stat().st_mode)
            if mode & 0o7000:
                raise Stop('STOP_UNSAFE_FILE_MODE')
            modes[name] = mode
    return modes


def _is_digest(value, length):
    return (type(value) is str and len(value) == length
            and all(c in '0123456789abcdef' for c in value))


def sealed_receipt(fields):
    result = dict(fields)
    result['receipt_sha256'] = sha256(encoded(fields))
    return result


def checked_receipt(path, fields, code):
    """Digest AND semantic contract must match; never trust a marker's claim."""
    try:
        receipt = read_json(path)
    except Stop:
        raise Stop(code) from None
    if (type(receipt) is not dict
            or set(receipt) != set(fields) | {'receipt_sha256'}
            or not _is_digest(receipt.get('receipt_sha256'), 64)):
        raise Stop(code)
    for key, value in fields.items():
        if type(receipt[key]) is not type(value) or receipt[key] != value:
            raise Stop(code)
    if sha256(encoded(fields)) != receipt['receipt_sha256']:
        raise Stop(code)
    return receipt


def pending_fields(plan):
    return {'schema': 'AZCP008_SYNTHETIC_PENDING_V1',
            'plan_sha256': plan['plan_sha256']}


def applied_fields(plan, manifest):
    return {'schema': 'AZCP008_SYNTHETIC_APPLIED_V1',
            'plan_sha256': plan['plan_sha256'],
            'targets': plan['targets'], 'count': len(manifest['runtime']),
            'activation': 'NONE', 'private_db_writes': 'NONE',
            'physical_site': 'NOT_LIVE'}


def rollback_fields(plan, manifest):
    return {'schema': 'AZCP008_SYNTHETIC_ROLLBACK_V1',
            'plan_sha256': plan['plan_sha256'],
            'restored': len(manifest['runtime']),
            'private_db_writes': 'NONE', 'site_traffic': 'NONE'}


def verify_state_markers(plan, manifest, state):
    """Validate all present receipts before any state-based action or write."""
    pending = state / 'pending.json'
    applied = state / 'applied.json'
    rolled = state / 'rolled_back.json'
    if pending.exists() or pending.is_symlink():
        checked_receipt(pending, pending_fields(plan),
                        'STOP_PENDING_RECEIPT_TAMPERED')
    if applied.exists() or applied.is_symlink():
        checked_receipt(applied, applied_fields(plan, manifest),
                        'STOP_APPLIED_RECEIPT_TAMPERED')
    if rolled.exists() or rolled.is_symlink():
        checked_receipt(rolled, rollback_fields(plan, manifest),
                        'STOP_ROLLBACK_RECEIPT_TAMPERED')
    return pending.exists(), applied.exists(), rolled.exists()


def verify_source(manifest, source_root):
    if not source_root.is_dir():
        raise Stop('STOP_SOURCE_ROOT')
    for item in manifest['runtime']:
        raw = safe_read(source_root, item['path'])
        if raw is None or len(raw) != item['bytes'] or blob(raw) != item['blob']:
            raise Stop('STOP_SOURCE_BLOB_MISMATCH')
    return {item['path']: item['blob'] for item in manifest['runtime']}


def read_json(path):
    check_no_symlink(path)
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, UnicodeError, ValueError, OSError):
        raise Stop('STOP_STATE_MISSING_OR_INVALID') from None


def atomic_write(path, data, *, mode=0o600):
    check_no_symlink(path)
    if type(mode) is not int or not 0 <= mode <= 0o777:
        raise Stop('STOP_UNSAFE_FILE_MODE')
    if not path.parent.is_dir():
        raise Stop('STOP_STATE_PARENT')
    temp = path.with_name(path.name + '.azcp008-new')
    if temp.exists() or temp.is_symlink():
        raise Stop('STOP_PENDING_TEMP')
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def report(mode, status, **fields):
    return {'mode': mode, 'status': status, 'source_only': True,
            'physical_host_touched': False, **fields}


def lab_paths(lab):
    lab = lab.absolute()
    if not lab.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise Stop('STOP_NOT_TEMP_LAB')
    check_no_symlink(lab)
    if not lab.is_dir() or stat.S_IMODE(lab.stat().st_mode) & 0o077:
        raise Stop('STOP_SYNTHETIC_ACL')
    marker = lab / '.azcp008-synthetic-lab'
    check_no_symlink(marker)
    if not marker.is_file() or marker.read_text(encoding='utf-8') != MARKER:
        raise Stop('STOP_SYNTHETIC_MARKER')
    source = lab / 'source'
    target = lab / 'target'
    state = lab / 'state'
    for p in (source, target, state):
        check_no_symlink(p)
        if not p.is_dir() or stat.S_IMODE(p.stat().st_mode) & 0o077:
            raise Stop('STOP_SYNTHETIC_DIR')
    return source, target, state


def take_baseline(manifest, target):
    return {item['path']: (blob(data) if (data := safe_read(target, item['path']))
                            is not None else None) for item in manifest['runtime']}


def check_lab_manifest(manifest, lab):
    # The fixture manifest itself must be inside the marked lab.
    if not (lab / 'manifest.json').is_file():
        raise Stop('STOP_LAB_MANIFEST')
    return sha256((lab / 'manifest.json').read_bytes())


def preflight(manifest, lab, source, target, state):
    verify_source(manifest, source)
    current = take_baseline(manifest, target)
    if any((state / n).exists() or (state / n).is_symlink()
           for n in ('pending.json', 'applied.json', 'rolled_back.json')):
        plan = get_plan(manifest, lab, state)
        pending, applied, rolled = verify_state_markers(plan, manifest, state)
        if pending:
            raise Stop('STOP_INCOMPLETE_APPLY_REQUIRES_ROLLBACK')
        if applied:
            raise Stop('STOP_ALREADY_APPLIED')
        if rolled:
            raise Stop('STOP_ALREADY_ROLLED_BACK')
    return current


def get_plan(manifest, lab, state):
    plan = read_json(state / 'plan.json')
    keys = {'schema', 'source_head', 'source_tree', 'manifest_sha256',
            'baseline', 'baseline_modes', 'targets', 'plan_sha256'}
    if type(plan) is not dict or set(plan) != keys:
        raise Stop('STOP_PLAN_TAMPERED')
    check = plan.copy()
    proof = check.pop('plan_sha256')
    if not _is_digest(proof, 64) or sha256(encoded(check)) != proof:
        raise Stop('STOP_PLAN_TAMPERED')
    if plan['schema'] != 'AZCP008_SYNTHETIC_PLAN_V1':
        raise Stop('STOP_PLAN_TAMPERED')
    if plan['manifest_sha256'] != check_lab_manifest(manifest, lab):
        raise Stop('STOP_MANIFEST_CHANGED')
    if (plan['source_head'] != manifest['source_head']
            or plan['source_tree'] != manifest['source_tree']):
        raise Stop('STOP_SOURCE_COMMIT_DRIFT')
    paths = {item['path'] for item in manifest['runtime']}
    if (type(plan['baseline']) is not dict
            or type(plan['baseline_modes']) is not dict
            or type(plan['targets']) is not dict
            or set(plan['baseline']) != paths
            or set(plan['baseline_modes']) != paths
            or set(plan['targets']) != paths):
        raise Stop('STOP_PLAN_SCOPE')
    expected = {item['path']: item['blob'] for item in manifest['runtime']}
    if plan['targets'] != expected:
        raise Stop('STOP_PLAN_TAMPERED')
    for path in paths:
        b = plan['baseline'][path]
        m = plan['baseline_modes'][path]
        if (b is not None and not _is_digest(b, 40)):
            raise Stop('STOP_PLAN_TAMPERED')
        if b is None and m is not None:
            raise Stop('STOP_PLAN_TAMPERED')
        if b is not None and (type(m) is not int or not 0 <= m <= 0o777):
            raise Stop('STOP_PLAN_TAMPERED')
    return plan


def make_plan(manifest, lab, source, target, state):
    baseline = preflight(manifest, lab, source, target, state)
    modes = take_modes(manifest, target)
    if (state / 'plan.json').exists():
        raise Stop('STOP_PLAN_EXISTS')
    d = {'schema': 'AZCP008_SYNTHETIC_PLAN_V1',
         'source_head': manifest['source_head'], 'source_tree': manifest['source_tree'],
         'manifest_sha256': check_lab_manifest(manifest, lab), 'baseline': baseline, 'baseline_modes': modes,
         'targets': {item['path']: item['blob'] for item in manifest['runtime']}}
    d['plan_sha256'] = sha256(encoded(d))
    atomic_write(state / 'plan.json', encoded(d))
    return d


def verify_baseline(plan, manifest, target):
    if (take_baseline(manifest, target) != plan['baseline']
            or take_modes(manifest, target) != plan['baseline_modes']):
        raise Stop('STOP_TARGET_CHANGED_SINCE_PLAN')


def read_backup_bytes(path, expected_blob):
    """Read verified private backup data before a single rollback write."""
    check_no_symlink(path)
    try:
        before = path.stat()
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or before.st_size > MAX_FILE_SIZE
                or stat.S_IMODE(before.st_mode) != 0o600):
            raise Stop('STOP_BACKUP_TAMPERED')
        raw = path.read_bytes()
        after = path.stat()
    except OSError:
        raise Stop('STOP_BACKUP_TAMPERED') from None
    if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
            or blob(raw) != expected_blob):
        raise Stop('STOP_BACKUP_TAMPERED')
    return raw


def backup_files(plan, manifest, target, state):
    backup = state / 'backup'
    if backup.exists():
        raise Stop('STOP_BACKUP_EXISTS')
    backup.mkdir(mode=0o700)
    for item in manifest['runtime']:
        name = item['path']
        data = safe_read(target, name)
        if data is not None:
            path = backup.joinpath(*PurePosixPath(name).parts)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            check_no_symlink(path)
            with path.open('xb') as f:
                f.write(data)
            path.chmod(0o600)
            read_backup_bytes(path, plan['baseline'][name])
    return backup


def apply(manifest, lab, source, target, state, *, fault_after=None):
    plan = get_plan(manifest, lab, state)
    pending, applied, rolled = verify_state_markers(plan, manifest, state)
    if pending or applied or rolled:
        raise Stop('STOP_ALREADY_APPLIED_OR_PENDING')
    verify_source(manifest, source)
    verify_baseline(plan, manifest, target)
    backup_files(plan, manifest, target, state)
    atomic_write(state / 'pending.json', encoded(sealed_receipt(pending_fields(plan))))
    count = 0
    for item in manifest['runtime']:
        name = item['path']
        src = safe_read(source, name)
        if src is None or blob(src) != item['blob']:
            raise Stop('STOP_SOURCE_CHANGED_BEFORE_APPLY')
        dest = target.joinpath(*PurePosixPath(name).parts)
        check_no_symlink(dest)
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(dest, src)
        count += 1
        if fault_after is not None and count == fault_after:
            raise Stop('STOP_SYNTHETIC_INTERRUPTION')
    actual = take_baseline(manifest, target)
    if (actual != plan['targets']
            or any(mode != 0o600 for mode in take_modes(manifest, target).values())):
        raise Stop('STOP_APPLY_VERIFY')
    receipt = sealed_receipt(applied_fields(plan, manifest))
    atomic_write(state / 'applied.json', encoded(receipt))
    (state / 'pending.json').unlink()
    return receipt


def verify(manifest, lab, source, target, state):
    plan = get_plan(manifest, lab, state)
    pending, applied, rolled = verify_state_markers(plan, manifest, state)
    if rolled:
        raise Stop('STOP_ALREADY_ROLLED_BACK')
    if pending:
        raise Stop('STOP_INCOMPLETE_APPLY_REQUIRES_ROLLBACK')
    if not applied:
        raise Stop('STOP_NO_APPLIED_RECEIPT')
    receipt = checked_receipt(
        state / 'applied.json', applied_fields(plan, manifest),
        'STOP_APPLIED_RECEIPT_TAMPERED')
    verify_source(manifest, source)
    if (take_baseline(manifest, target) != plan['targets']
            or any(mode != 0o600 for mode in take_modes(manifest, target).values())):
        raise Stop('STOP_INSTALLED_BLOB_DRIFT')
    return receipt


def rollback(manifest, lab, source, target, state):
    plan = get_plan(manifest, lab, state)
    pending, applied, rolled = verify_state_markers(plan, manifest, state)
    if rolled:
        raise Stop('STOP_ALREADY_ROLLED_BACK')
    if not (pending or applied):
        raise Stop('STOP_NO_APPLY_STATE')
    backup = state / 'backup'
    check_no_symlink(backup)
    if not backup.is_dir() or stat.S_IMODE(backup.stat().st_mode) & 0o077:
        raise Stop('STOP_BACKUP_MISSING')
    # Check EVERY target and backup before any rollback write: never overwrite
    # an unrecognized new file / another operator's concurrent changes.
    current = take_baseline(manifest, target)
    current_modes = take_modes(manifest, target)
    backup_bytes = {}
    for item in manifest['runtime']:
        name = item['path']
        allowed = {(plan['baseline'][name], plan['baseline_modes'][name]),
                   (plan['targets'][name], 0o600)}
        if (current[name], current_modes[name]) not in allowed:
            raise Stop('STOP_FOREIGN_TARGET_CHANGE')
        path = backup.joinpath(*PurePosixPath(name).parts)
        check_no_symlink(path)
        if plan['baseline'][name] is None:
            if path.exists() or path.is_symlink():
                raise Stop('STOP_UNEXPECTED_BACKUP')
        else:
            backup_bytes[name] = read_backup_bytes(path, plan['baseline'][name])
    for item in manifest['runtime']:
        name = item['path']
        path = target.joinpath(*PurePosixPath(name).parts)
        if plan['baseline'][name] is None:
            if path.exists():
                path.unlink()
        else:
            old = backup_bytes[name]
            atomic_write(path, old, mode=plan['baseline_modes'][name])
    if (take_baseline(manifest, target) != plan['baseline']
            or take_modes(manifest, target) != plan['baseline_modes']):
        raise Stop('STOP_ROLLBACK_VERIFY')
    receipt = sealed_receipt(rollback_fields(plan, manifest))
    atomic_write(state / 'rolled_back.json', encoded(receipt))
    if (state / 'pending.json').exists():
        (state / 'pending.json').unlink()
    return receipt


def dispatch(args):
    if args.mode == 'source-check':
        if not args.manifest or not args.source_root:
            raise Stop('STOP_SOURCE_ARGS')
        manifest = load_manifest(args.manifest.absolute())
        files = verify_source(manifest, args.source_root.absolute())
        return report('source-check', 'PASS', count=len(files),
                      source_head=manifest['source_head'], source_tree=manifest['source_tree'])
    if not args.synthetic_lab:
        raise Stop('STOP_PRODUCTION_MODE_NOT_AUTHORIZED')
    lab = args.synthetic_lab.absolute()
    source, target, state = lab_paths(lab)
    manifest = load_manifest(lab / 'manifest.json')
    if args.mode == 'preflight':
        current = preflight(manifest, lab, source, target, state)
        return report('preflight', 'PASS', count=len(current), target_live='NO')
    if args.mode == 'plan':
        plan = make_plan(manifest, lab, source, target, state)
        return report('plan', 'PASS', plan_sha256=plan['plan_sha256'])
    if args.mode == 'apply':
        receipt = apply(manifest, lab, source, target, state, fault_after=args.inject_fault_after)
        return report('apply', 'PASS', receipt_sha256=receipt['receipt_sha256'],
                      count=receipt['count'])
    if args.mode == 'verify':
        receipt = verify(manifest, lab, source, target, state)
        return report('verify', 'PASS', receipt_sha256=receipt['receipt_sha256'])
    if args.mode == 'rollback':
        receipt = rollback(manifest, lab, source, target, state)
        return report('rollback', 'PASS', receipt_sha256=receipt['receipt_sha256'])
    raise Stop('STOP_INVALID_MODE')


def main(argv=None):
    parser = argparse.ArgumentParser(description='SOURCE-ONLY synthetic guarded installer; NO live deploy')
    parser.add_argument('--mode', required=True,
                        choices=('source-check','preflight','plan','apply','verify','rollback'))
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--source-root', type=Path)
    parser.add_argument('--synthetic-lab', type=Path)
    parser.add_argument('--inject-fault-after', type=int,
                        help='Synthetic interruption test ONLY; never real usage')
    args = parser.parse_args(argv)
    try:
        result = dispatch(args)
    except (Stop, OSError, ValueError, PermissionError) as exc:
        message = str(exc)
        print(json.dumps(report(args.mode,'STOP',reason=message
                                if message.startswith('STOP_') else 'STOP_UNEXPECTED'),
                         ensure_ascii=False, sort_keys=True))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
