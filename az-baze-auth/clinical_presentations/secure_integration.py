"""AZ-CP-002 SOURCE-ONLY trusted adapter to encrypted clinical HTTP.

No AZ BAZE app import, no route registration, no schema creation and no
production key or scanner configuration. These must all be approved separately.
"""
from __future__ import annotations

from . import encrypted_store
from .integration import _authenticated_user_id, explicit_create_permission, SCOPE_KEY
from .secure_web import make_secure_blueprint


def build_secure_source_only_adapter(
    *, existing_auth_db, open_private_case_db, external_key_ring,
    local_antivirus_scan, font_paths,
):
    """Combine the existing authenticated AZ BAZE user with secure media I/O.

    existing_auth_db() must return the actual authenticated request's auth DB.
    open_private_case_db() must open the EXACT clinical file named by the
    trusted AZBAZE_CLINICAL_CASE_DB server setting; secure_web verifies inode.
    key/scanner providers remain external and never come from request data.
    """
    def principal():
        return _authenticated_user_id(), SCOPE_KEY

    def can_create():
        actor_id = _authenticated_user_id()
        return explicit_create_permission(existing_auth_db(), actor_id)

    return make_secure_blueprint(
        trusted_principal=principal,
        open_private_case_db=open_private_case_db,
        existing_auth_db=existing_auth_db,
        can_create_case=can_create,
        external_key_ring=external_key_ring,
        local_antivirus_scan=local_antivirus_scan,
        font_paths=font_paths,
    )
