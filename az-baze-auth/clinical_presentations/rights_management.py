"""AZ-CP-001 SOURCE-ONLY clinical permission policy for existing AZ BAZE users.

Sensitive clinical permissions are never automatic admin permissions and are
never changed by the generic user edit form. An owner-authorized workflow must
explicitly assign/revoke them using set_clinical_create_permission().
No web endpoints, production migrations or UI are implemented here.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sqlite3

CLINICAL_CREATE_PERMISSION = "clinical_presentations_create"
CLINICAL_PERMISSION_KEYS = frozenset({CLINICAL_CREATE_PERMISSION})


def ordinary_permissions_with_preserved_clinical(requested, previously_explicit):
    """Preserve existing sensitive clinical rights during ordinary user edits.

    The caller must not be able to forge a clinical checkbox or erase a right
    by omitting it from a generic submitted form.
    """
    return (set(requested) - CLINICAL_PERMISSION_KEYS) | (
        set(previously_explicit) & CLINICAL_PERMISSION_KEYS
    )


@contextmanager
def _transaction(conn: sqlite3.Connection):
    if conn.in_transaction:
        raise RuntimeError("Nested clinical permission transaction")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _positive_id(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid user ID")
    return value


def set_clinical_create_permission(
    conn: sqlite3.Connection, *, actor_id: int, target_id: int,
    enabled: bool, trusted_owner_email: str,
) -> bool:
    """Owner-only, auditable explicit grant/revoke.

    trusted_owner_email MUST come from server configuration, never the form.
    The actor must be a live authenticated user, not a boolean is_admin
    or a client-supplied is_owner flag. The caller must independently verify
    normal web-session authentication and CSRF before invoking this service.

    Returns True only when the stored right actually changes.
    """
    _positive_id(actor_id)
    _positive_id(target_id)
    if type(enabled) is not bool:
        raise ValueError("Grant value must be boolean")
    if not isinstance(trusted_owner_email, str) or not trusted_owner_email.strip():
        raise PermissionError("Owner configuration missing")
    owner_email = trusted_owner_email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", owner_email):
        raise PermissionError("Invalid owner configuration")

    with _transaction(conn):
        owner = conn.execute(
            "SELECT email,active,must_change_password FROM users WHERE id=?",
            (actor_id,),
        ).fetchone()
        if (owner is None or owner[1] != 1 or owner[2] != 0
                or str(owner[0]).strip().casefold() != owner_email):
            raise PermissionError("Only active configured owner may change clinical rights")

        target = conn.execute(
            "SELECT active FROM users WHERE id=?", (target_id,)
        ).fetchone()
        if target is None:
            raise ValueError("Target user not found")
        if enabled and target[0] != 1:
            raise PermissionError("Cannot grant clinical creation to inactive account")

        existing = conn.execute(
            "SELECT 1 FROM permissions WHERE user_id=? AND section=?",
            (target_id, CLINICAL_CREATE_PERMISSION),
        ).fetchone() is not None
        changed = existing != enabled
        if changed:
            if enabled:
                conn.execute(
                    "INSERT INTO permissions(user_id,section) VALUES(?,?)",
                    (target_id, CLINICAL_CREATE_PERMISSION),
                )
            else:
                conn.execute(
                    "DELETE FROM permissions WHERE user_id=? AND section=?",
                    (target_id, CLINICAL_CREATE_PERMISSION),
                )
            conn.execute(
                "INSERT INTO audit_log(actor_user_id, action, target_user_id, details, created_at) "
                "VALUES(?,?,?,?,?)",
                (
                    actor_id, "clinical_create_granted" if enabled else "clinical_create_revoked",
                    target_id, "explicit=1",
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
    return changed
