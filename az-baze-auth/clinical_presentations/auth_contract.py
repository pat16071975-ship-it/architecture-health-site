"""Shared AZ BAZE clinical authentication contract; no legacy web import.

The existing trusted scope and explicit permission checks are shared unchanged
by the two adapters. This module does not mount routes or open a database.
"""
from __future__ import annotations

from flask import abort, g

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
