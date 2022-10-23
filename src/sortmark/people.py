"""Role assignment, authorization and user activation rules.

Assignments live in ``user_roles`` with an assigned/revoked date pair;
revoking never deletes history. A user's effective permissions are
the union of the permission lists stored as data on their active
roles. Every mutation writes its audit row in the same transaction.
"""

from __future__ import annotations

from sortmark.audit import record_audit
from sortmark.errors import ConflictError
from sortmark.records import get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date

ADMIN_PERMISSION = "user.admin"


def parse_permissions(text: str) -> tuple[str, ...]:
    """Split a stored permission list back into tokens."""
    return tuple(token.strip() for token in text.split(",") if token.strip())


def grants_admin(permissions: str) -> bool:
    tokens = parse_permissions(permissions)
    return ADMIN_PERMISSION in tokens or "*" in tokens


def active_admin_count(store: Store) -> int:
    """Active users holding an active role that grants user.admin."""
    value = store.scalar(
        "SELECT COUNT(DISTINCT u.id) FROM users u "
        "JOIN user_roles ur ON ur.user_id = u.id AND ur.revoked_on = '' "
        "JOIN roles r ON r.id = ur.role_id AND r.status = 'active' "
        "WHERE u.status = 'active' AND ("
        "',' || r.permissions || ',' LIKE '%,user.admin,%' "
        "OR ',' || r.permissions || ',' LIKE '%,*,%')"
    )
    return int(str(value))


def user_permissions(store: Store, user_id: int) -> frozenset[str]:
    """Union of permissions from the user's active roles."""
    rows = store.query(
        "SELECT r.permissions FROM user_roles ur "
        "JOIN roles r ON r.id = ur.role_id "
        "WHERE ur.user_id = ? AND ur.revoked_on = '' AND r.status = 'active'",
        (user_id,),
    )
    granted: set[str] = set()
    for row in rows:
        granted.update(parse_permissions(str(row["permissions"])))
    return frozenset(granted)


def authorize(store: Store, user_id: int, permission: str) -> bool:
    """True when the user is active and a role grants ``permission``."""
    row = store.query_one("SELECT status FROM users WHERE id = ?", (user_id,))
    if row is None or row["status"] != "active":
        return False
    granted = user_permissions(store, user_id)
    return permission in granted or "*" in granted


def _is_sole_admin(store: Store, user_id: int) -> bool:
    if active_admin_count(store) != 1:
        return False
    return authorize(store, user_id, ADMIN_PERMISSION)


def assign_role(
    store: Store,
    registry: SpecRegistry,
    user_id: int,
    role_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Assign an active role to a user; duplicates are a conflict."""
    assigned_on = require_date("on_date", on_date)
    user = get_record(store, registry, "user", user_id)
    role = get_record(store, registry, "role", role_id)
    if user["status"] == "deactivated":
        raise ConflictError(f"user {user['code']} is deactivated")
    if role["status"] != "active":
        raise ConflictError(f"role {role['code']} is not active")
    existing = store.query_one(
        "SELECT id FROM user_roles WHERE user_id = ? AND role_id = ? AND revoked_on = ''",
        (user_id, role_id),
    )
    if existing is not None:
        raise ConflictError(f"user {user['code']} already holds role {role['code']}")
    with store.transaction() as conn:
        cursor = conn.execute(
            "INSERT INTO user_roles (user_id, role_id, assigned_on, assigned_by) "
            "VALUES (?, ?, ?, ?)",
            (user_id, role_id, assigned_on, actor),
        )
        assignment_id = int(cursor.lastrowid or 0)
        record_audit(
            conn,
            actor=actor,
            action="assign_role",
            entity="user",
            record_id=user_id,
            detail={"role": role["code"], "role_id": role_id, "on": assigned_on},
        )
    row = store.query_one("SELECT * FROM user_roles WHERE id = ?", (assignment_id,))
    if row is None:  # pragma: no cover - row was just inserted
        raise ConflictError("role assignment vanished after insert")
    return row
