"""AZ-CP-001 SOURCE-ONLY adapter to the existing AZ BAZE authentication model.

No import from app.py and no blueprint registration. Must not be enabled without
a versioned migration, independent audit and approval for medical storage.

Global permissions are checked from *explicit* permissions rows, NOT from the
existing user_permissions() admin expansion; case ACLs remain mandatory in the
clinical store itself. The single AZ BAZE tenant is represented by a fixed,
trusted scope; no clinic/organization dimension is invented.
"""
from __future__ import annotations

import sqlite3

from flask import abort, g

from .web import make_blueprint

GLOBAL_PERMISSION = "clinical_presentations_create"
SCOPE_KEY = "az-baze"


def _authenticated_user_id():
    """Only trust AZ BAZE's pre-request, active user row."""
    user = getattr(g, "user", None)
    if user is None:
        abort(403)
    try:
        user_id, active, change_password = user["id"], user["active"], user["must_change_password"]
    except (TypeError, KeyError, IndexError):
        abort(403)
    if type(user_id) is not int or user_id <= 0 or active != 1 or change_password != 0:
        abort(403)
    return user_id


def explicit_create_permission(db_connection, user_id):
    """Do not treat admin, owner or section menu permissions as clinical consent."""
    if type(user_id) is not int or user_id <= 0:
        return False
    return db_connection.execute(
        "SELECT 1 FROM permissions WHERE user_id=? AND section=? LIMIT 1",
        (user_id, GLOBAL_PERMISSION),
    ).fetchone() is not None


def build_source_only_adapter(*, existing_auth_db, open_private_case_db, font_paths):
    """Construct an unregistered blueprint from trusted, injected dependencies.

    existing_auth_db() must return the request's authenticated AZ BAZE SQLite
    connection, with active user loaded by AZ BAZE before_request.

    open_private_case_db() must return a fresh protected connection with the
    explicit cp_* schema already migrated by an authorized release.
    Never pass the auth database as the medical image store by default.
    """
    def principal():
        return _authenticated_user_id(), SCOPE_KEY

    def can_create():
        actor_id = _authenticated_user_id()
        return explicit_create_permission(existing_auth_db(), actor_id)

    return make_blueprint(
        trusted_principal=principal,
        open_database=open_private_case_db,
        font_paths=font_paths,
        can_create_case=can_create,
        case_access_auth_db=existing_auth_db,
    )
