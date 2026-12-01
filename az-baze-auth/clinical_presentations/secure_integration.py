"""AZ-CP-002 SOURCE-ONLY trusted AZ BAZE adapter for encrypted HTTP routes.

Unregistered. Never wire into app.py/server.py without owner approval and a
separate physical storage/key/AV/backup release. No migrations or DDL here.
"""
from __future__ import annotations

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

    return make_secure_blueprint(
        trusted_principal=principal,
        open_private_case_db=open_private_case_db,
        existing_auth_db=existing_auth_db,
        explicit_create_permission=can_create,
        encryption_keyring=encryption_keyring,
        local_antivirus_scan=local_antivirus_scan,
        font_paths=font_paths,
    )
