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


def atomic_write(path, data):
    check_no_symlink(path)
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
    if (state / 'pending.json').exists():
        raise Stop('STOP_INCOMPLETE_APPLY_REQUIRES_ROLLBACK')
    if (state / 'applied.json').exists():
        raise Stop('STOP_ALREADY_APPLIED')
    return current


def get_plan(manifest, lab, state):
    plan = read_json(state / 'plan.json')
    check = plan.copy()
    proof = check.pop('plan_sha256', None)
    if sha256(encoded(check)) != proof:
        raise Stop('STOP_PLAN_TAMPERED')
    if plan.get('manifest_sha256') != check_lab_manifest(manifest, lab):
        raise Stop('STOP_MANIFEST_CHANGED')
    if plan.get('source_head') != manifest['source_head'] or plan.get('source_tree') != manifest['source_tree']:
        raise Stop('STOP_SOURCE_COMMIT_DRIFT')
    if set(plan.get('baseline', {})) != {item['path'] for item in manifest['runtime']}:
        raise Stop('STOP_PLAN_SCOPE')
    return plan


def make_plan(manifest, lab, source, target, state):
    baseline = preflight(manifest, lab, source, target, state)
    if (state / 'plan.json').exists():
        raise Stop('STOP_PLAN_EXISTS')
    d = {'schema': 'AZCP008_SYNTHETIC_PLAN_V1',
         'source_head': manifest['source_head'], 'source_tree': manifest['source_tree'],
         'manifest_sha256': check_lab_manifest(manifest, lab), 'baseline': baseline,
         'targets': {item['path']: item['blob'] for item in manifest['runtime']}}
    d['plan_sha256'] = sha256(encoded(d))
    atomic_write(state / 'plan.json', encoded(d))
    return d


def verify_baseline(plan, manifest, target):
    if take_baseline(manifest, target) != plan['baseline']:
        raise Stop('STOP_TARGET_CHANGED_SINCE_PLAN')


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
            if blob(path.read_bytes()) != plan['baseline'][name]:
                raise Stop('STOP_BACKUP_CHECKSUM')
    return backup


def apply(manifest, lab, source, target, state, *, fault_after=None):
    plan = get_plan(manifest, lab, state)
    if (state / 'applied.json').exists() or (state / 'pending.json').exists():
        raise Stop('STOP_ALREADY_APPLIED_OR_PENDING')
    verify_source(manifest, source)
    verify_baseline(plan, manifest, target)
    backup_files(plan, manifest, target, state)
    atomic_write(state / 'pending.json', encoded({'plan_sha256': plan['plan_sha256']}))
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
    if actual != plan['targets']:
        raise Stop('STOP_APPLY_VERIFY')
    receipt = {'schema': 'AZCP008_SYNTHETIC_APPLIED_V1',
               'plan_sha256': plan['plan_sha256'], 'targets': actual,
               'count': count, 'activation': 'NONE',
               'private_db_writes': 'NONE', 'physical_site': 'NOT_LIVE'}
    receipt['receipt_sha256'] = sha256(encoded(receipt))
    atomic_write(state / 'applied.json', encoded(receipt))
    (state / 'pending.json').unlink()
    return receipt


def verify(manifest, lab, source, target, state):
    plan = get_plan(manifest, lab, state)
    receipt = read_json(state / 'applied.json')
    proof = receipt.get('receipt_sha256')
    raw = {k: v for k, v in receipt.items() if k != 'receipt_sha256'}
    if (sha256(encoded(raw)) != proof or receipt.get('plan_sha256') != plan['plan_sha256']
            or (state / 'pending.json').exists()):
        raise Stop('STOP_RECEIPT_TAMPERED')
    verify_source(manifest, source)
    if take_baseline(manifest, target) != plan['targets']:
        raise Stop('STOP_INSTALLED_BLOB_DRIFT')
    return receipt


def rollback(manifest, lab, source, target, state):
    plan = get_plan(manifest, lab, state)
    if (state / 'rolled_back.json').exists():
        raise Stop('STOP_ALREADY_ROLLED_BACK')
    if not ((state / 'pending.json').exists() or (state / 'applied.json').exists()):
        raise Stop('STOP_NO_APPLY_STATE')
    backup = state / 'backup'
    if not backup.is_dir():
        raise Stop('STOP_BACKUP_MISSING')
    # Check EVERY target and backup before any rollback write: never overwrite
    # an unrecognized new file / another operator's concurrent changes.
    current = take_baseline(manifest, target)
    for item in manifest['runtime']:
        name = item['path']
        if current[name] not in {plan['baseline'][name], plan['targets'][name]}:
            raise Stop('STOP_FOREIGN_TARGET_CHANGE')
        path = backup.joinpath(*PurePosixPath(name).parts)
        check_no_symlink(path)
        if plan['baseline'][name] is None:
            if path.exists():
                raise Stop('STOP_UNEXPECTED_BACKUP')
        else:
            if not path.is_file() or blob(path.read_bytes()) != plan['baseline'][name]:
                raise Stop('STOP_BACKUP_TAMPERED')
    for item in manifest['runtime']:
        name = item['path']
        path = target.joinpath(*PurePosixPath(name).parts)
        if plan['baseline'][name] is None:
            if path.exists():
                path.unlink()
        else:
            old = backup.joinpath(*PurePosixPath(name).parts).read_bytes()
            atomic_write(path, old)
    if take_baseline(manifest, target) != plan['baseline']:
        raise Stop('STOP_ROLLBACK_VERIFY')
    receipt = {'schema': 'AZCP008_SYNTHETIC_ROLLBACK_V1',
               'plan_sha256': plan['plan_sha256'], 'restored': len(manifest['runtime']),
               'private_db_writes': 'NONE', 'site_traffic': 'NONE'}
    receipt['receipt_sha256'] = sha256(encoded(receipt))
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
