"""AZ-CP-001 SOURCE-ONLY adapter to the existing AZ BAZE authentication model.

No import from app.py and no blueprint registration. Must not be enabled without
a versioned migration, independent audit and approval for medical storage.

Global permissions are checked from *explicit* permissions rows, NOT from the
existing user_permissions() admin expansion; case ACLs remain mandatory in the
clinical store itself. The single AZ BAZE tenant is represented by a fixed,
trusted scope; no clinic/organization dimension is invented.
"""
from __future__ import annotations

from .auth_contract import (
    GLOBAL_PERMISSION, SCOPE_KEY, _authenticated_user_id, explicit_create_permission,
)
from .web import make_blueprint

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
