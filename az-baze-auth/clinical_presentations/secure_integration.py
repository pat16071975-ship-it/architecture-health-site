"""AZ-CP-002 SOURCE-ONLY trusted AZ BAZE adapter for encrypted HTTP routes.

Unregistered. Never wire into app.py/server.py without owner approval and a
separate physical storage/key/AV/backup release. No migrations or DDL here.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3

from flask import abort

from .integration import _authenticated_user_id, explicit_create_permission, SCOPE_KEY
from .secure_web import make_secure_blueprint


def build_secure_source_only_adapter(*, existing_auth_db, open_private_case_db,
                                     encryption_keyring, local_antivirus_scan,
                                     font_paths):
    """Inject authenticated user and scope from the server, not HTTP inputs.

    existing_auth_db() must return the actual AZ BAZE request's authenticated
    auth DB connection; open_private_case_db() must target the SAME private
    case/ACL DB used by AZBAZE_CLINICAL_CASE_DB for identity protection.
    The keyring must be obtained from a dedicated server-side key provider.
    """
    def principal():
        return _authenticated_user_id(), SCOPE_KEY

    def can_create():
        actor_id = _authenticated_user_id()
        return explicit_create_permission(existing_auth_db(), actor_id)

    def verified_private_database():
        """Fail closed if HTTP media/ACL DB differs from account protection DB."""
        configured = os.environ.get("AZBAZE_CLINICAL_CASE_DB", "").strip()
        if not configured:
            abort(503)
        db = None
        try:
            expected = Path(configured)
            if not expected.is_absolute() or expected.is_symlink():
                abort(503)
            expected = expected.resolve(strict=True)
            if not expected.is_file():
                abort(503)
            db = open_private_case_db()
            if not isinstance(db, sqlite3.Connection):
                abort(503)
            dbfiles = db.execute("PRAGMA database_list").fetchall()
            main = [row[2] for row in dbfiles if row[1] == "main"]
            if len(main) != 1 or not main[0] or len(dbfiles) != 1:
                abort(503)
            main_path = Path(main[0]).resolve(strict=True)
            expected_stat = expected.stat()
            actual_stat = main_path.stat()
            if (expected_stat.st_dev, expected_stat.st_ino) != (
                    actual_stat.st_dev, actual_stat.st_ino):
                abort(503)
            verified = db
            db = None
            return verified
        except (OSError, sqlite3.Error, ValueError):
            abort(503)
        finally:
            if db is not None:
                db.close()

    return make_secure_blueprint(
        trusted_principal=principal,
        open_private_case_db=verified_private_database,
        existing_auth_db=existing_auth_db,
        explicit_create_permission=can_create,
        encryption_keyring=encryption_keyring,
        local_antivirus_scan=local_antivirus_scan,
        font_paths=font_paths,
    )
