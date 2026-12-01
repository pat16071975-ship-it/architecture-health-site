"""AZ-CP-001 SOURCE-ONLY server-side case ACL administration.

No HTTP handlers or forms. Only a trusted, authenticated case manager may
call this code. The recipient is checked in the existing AZ BAZE auth database;
case rights and audit events are committed in the separate private case DB.
No automatic access is granted to global administrators.
"""
from __future__ import annotations

import sqlite3

from . import case_store

CAPABILITIES = frozenset({"view", "edit", "export", "manage"})


def list_case_access(private_case_db: sqlite3.Connection,
                     auth_db: sqlite3.Connection, *,
                     case_id: str, scope_key: str, actor_id: int):
    """Manager-only listing of employees and explicitly granted case rights.

    Personal user records never leave the auth DB; only the case manager
    receives names and capability labels, with no passwords or credentials.
    """
    if private_case_db is auth_db:
        raise RuntimeError("Case and authorization databases must be separate")
    if private_case_db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name IN ('users','permissions') LIMIT 1"
    ).fetchone() is not None:
        raise RuntimeError("Case and authorization databases must be separate")
    if auth_db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='cp_cases'"
    ).fetchone() is not None:
        raise RuntimeError("Case and authorization databases must be separate")
    case_store._require(private_case_db, case_id, scope_key, actor_id, "manage")
    employees = auth_db.execute(
        "SELECT id,full_name,active,must_change_password FROM users "
        "ORDER BY full_name COLLATE NOCASE,id LIMIT 1001"
    ).fetchall()
    if len(employees) > 1000:
        raise RuntimeError("Employee directory exceeds managed form limits")
    granted = private_case_db.execute(
        "SELECT actor_id,capability FROM cp_access WHERE case_id=? "
        "ORDER BY actor_id,capability", (case_id,)
    ).fetchall()
    by_id = {}
    for employee_id, permission in granted:
        by_id.setdefault(employee_id, []).append(permission)
    name_by_id = {user[0]: user[1] for user in employees}
    recipients = [
        {"id": row[0], "name": row[1]}
        for row in employees if row[2] == 1 and row[3] == 0
    ]
    grants = [
        {"id": employee_id,
         "name": name_by_id.get(employee_id, "Сотрудник #" + str(employee_id)),
         "capabilities": tuple(by_id[employee_id])}
        for employee_id in sorted(by_id)
    ]
    return recipients, grants


def change_case_access(
    private_case_db: sqlite3.Connection, auth_db: sqlite3.Connection, *,
    case_id: str, scope_key: str, actor_id: int, recipient_id: int,
    capabilities: tuple[str, ...], enabled: bool,
) -> bool:
    """Explicit grant/revoke, with audit, subject to existing case 'manage'.

    The HTTP layer must independently enforce authentication and CSRF.
    No implicit owner/system-admin power is permitted.
    """
    if private_case_db is auth_db:
        raise RuntimeError("Case and authorization databases must be separate")
    if private_case_db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name IN ('users','permissions') LIMIT 1"
    ).fetchone() is not None:
        raise RuntimeError("Case and authorization databases must be separate")
    if auth_db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cp_cases'"
    ).fetchone() is not None:
        raise RuntimeError("Case and authorization databases must be separate")
    case_store._actor(actor_id)
    case_store._actor(recipient_id)
    if type(enabled) is not bool:
        raise ValueError("Enabled must be a boolean")
    if not isinstance(capabilities, (tuple, list)):
        raise ValueError("Capabilities must be a sequence")
    selected = tuple(capabilities)
    if not selected or len(selected) != len(set(selected)) or not set(selected) <= CAPABILITIES:
        raise ValueError("Invalid case capabilities")
    case_store._require(private_case_db, case_id, scope_key, actor_id, "manage")
    if enabled and recipient_id == actor_id:
        raise PermissionError("Case manager cannot self-grant additional rights")

    user = auth_db.execute(
        "SELECT active,must_change_password FROM users WHERE id=?", (recipient_id,)
    ).fetchone()
    if user is None:
        raise PermissionError("Recipient not present in trusted AZ BAZE users")
    if enabled and (user[0] != 1 or user[1] != 0):
        raise PermissionError("Recipient is inactive or password change required")

    with case_store._write(private_case_db):
        case_store._require(private_case_db, case_id, scope_key, actor_id, "manage")
        # No downgrade can remove the last case manager, regardless of UI.
        if not enabled and "manage" in selected:
            has_manage = private_case_db.execute(
                "SELECT 1 FROM cp_access WHERE case_id=? AND actor_id=? "
                "AND capability='manage'",
                (case_id, recipient_id),
            ).fetchone() is not None
            if has_manage:
                managers = private_case_db.execute(
                    "SELECT COUNT(*) FROM cp_access WHERE case_id=? AND capability='manage'",
                    (case_id,),
                ).fetchone()[0]
                if managers <= 1:
                    raise PermissionError("Cannot revoke last case manager")

        changes = 0
        for capability in selected:
            if enabled:
                cursor = private_case_db.execute(
                    "INSERT OR IGNORE INTO cp_access(case_id,actor_id,capability) VALUES(?,?,?)",
                    (case_id, recipient_id, capability),
                )
            else:
                cursor = private_case_db.execute(
                    "DELETE FROM cp_access WHERE case_id=? AND actor_id=? AND capability=?",
                    (case_id, recipient_id, capability),
                )
            changes += cursor.rowcount
        if changes:
            case_store._audit(
                private_case_db, case_id, actor_id,
                "case_acl.grant" if enabled else "case_acl.revoke",
                "recipient_id=" + str(recipient_id) + ";caps=" + ",".join(sorted(selected)),
            )
    return changes > 0
