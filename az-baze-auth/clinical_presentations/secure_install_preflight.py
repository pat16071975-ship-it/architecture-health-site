"""AZ-CP-006 read-only, fail-closed physical installation preflight.

No DDL, migrations, data writes, key reads, AV invocation, Git changes, or
release. This proves only the selected source-only database/storage gates,
not readiness to treat real patient media or authorization to deploy.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sqlite3
import stat


def _no_symlink_components(path: Path):
    if not path.is_absolute():
        raise RuntimeError("AZCP_PREFLIGHT_STOP_PATH")
    for component in (path, *path.parents):
        try:
            if stat.S_ISLNK(component.lstat().st_mode):
                raise RuntimeError("AZCP_PREFLIGHT_STOP_SYMLINK")
        except OSError:
            raise RuntimeError("AZCP_PREFLIGHT_STOP_PATH") from None


def inspect(*, auth_path: Path, clinical_path: Path, private_root: Path):
    """Use read-only sqlite mode and metadata only, never inspect patient rows."""
    for name in (auth_path, clinical_path, private_root):
        _no_symlink_components(name)
    if auth_path == clinical_path:
        raise RuntimeError("AZCP_PREFLIGHT_STOP_DB_ISOLATION")
    if not private_root.is_dir() or not clinical_path.is_file():
        raise RuntimeError("AZCP_PREFLIGHT_STOP_PATH")
    if not clinical_path.is_relative_to(private_root):
        raise RuntimeError("AZCP_PREFLIGHT_STOP_DB_LOCATION")
    if clinical_path == private_root:
        raise RuntimeError("AZCP_PREFLIGHT_STOP_DB_LOCATION")
    root_permissions = stat.S_IMODE(private_root.stat().st_mode)
    db_permissions = stat.S_IMODE(clinical_path.stat().st_mode)
    if root_permissions & 0o077 or db_permissions & 0o077:
        raise RuntimeError("AZCP_PREFLIGHT_STOP_ACL")
    if not auth_path.is_file():
        raise RuntimeError("AZCP_PREFLIGHT_STOP_AUTH_DB")
    a, b = auth_path.stat(), clinical_path.stat()
    if (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino):
        raise RuntimeError("AZCP_PREFLIGHT_STOP_DB_ISOLATION")
    connection = None
    try:
        # mode=ro never creates a new SQLite database if the path is wrong.
        connection = sqlite3.connect(
            clinical_path.as_uri() + "?mode=ro", uri=True, timeout=1.0,
        )
        connection.execute("PRAGMA query_only=ON")
        names = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        required = {
            "cp_cases", "cp_access", "cp_stages", "cp_audit",
            "cp_enc_originals", "cp_enc_versions",
        }
        if not required <= names or {"users", "permissions"} & names:
            raise RuntimeError("AZCP_PREFLIGHT_STOP_SCHEMA")
        # A legacy prototype created cp_media and cp_versions as plaintext
        # tables. They may exist for migration compatibility, but must be empty.
        for table in ("cp_media", "cp_versions"):
            if table in names and connection.execute(
                    "SELECT 1 FROM " + table + " LIMIT 1").fetchone():
                raise RuntimeError("AZCP_PREFLIGHT_STOP_PLAINTEXT")
    except sqlite3.Error:
        raise RuntimeError("AZCP_PREFLIGHT_STOP_PRIVATE_DB") from None
    finally:
        if connection is not None:
            connection.close()
    return {
        "read_only": "PASS",
        "private_db_separate": "PASS",
        "no_symlinks": "PASS",
        "private_permissions": "PASS",
        "encrypted_schema": "PASS",
        "plaintext_legacy_rows": "NONE",
        "key_and_AV": "NOT_CHECKED_G1",
        "site_publication": "NOT_AUTHORIZED",
    }


def main():
    parser = argparse.ArgumentParser(
        description="READ-ONLY AZ clinical installation preflight; never applies"
    )
    parser.add_argument("--auth-db", type=Path, required=True)
    parser.add_argument("--clinical-db", type=Path, required=True)
    parser.add_argument("--private-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = inspect(auth_path=args.auth_db, clinical_path=args.clinical_db,
                         private_root=args.private_root)
    except RuntimeError as err:
        parser.exit(2, str(err) + "\n")
    for key, value in report.items():
        print(key.upper() + "=" + value)


if __name__ == "__main__":
    main()
