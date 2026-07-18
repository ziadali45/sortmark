"""Role assignment, authorization and user activation rules.

Assignments live in ``user_roles`` with an assigned/revoked date pair;
revoking never deletes history. Effective permissions are the union
of the lists stored as data on a user's active roles.
"""

from sortmark.audit import record_audit
from sortmark.records import get_record, transition_record
from sortmark.store import Record, Records, Registry, Store, atomic
from sortmark.validation import AuthorizationError, ConflictError, require_date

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
        "WHERE u.status = 'active' AND (',' || r.permissions || ',' LIKE '%,user.admin,%' "
        "OR ',' || r.permissions || ',' LIKE '%,*,%')"
    )
    return int(str(value))


def user_permissions(store: Store, user_id: int) -> frozenset[str]:
    """Union of permissions from the user's active roles."""
    rows = store.query(
        "SELECT r.permissions FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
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


@atomic
def assign_role(
    store: Store,
    registry: Registry,
    user_id: int,
    role_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> Record:
    """Assign an active role to a user; duplicates are a conflict.

    Status and duplicate checks run inside the write transaction
    so concurrent assignments cannot both pass.
    """
    assigned_on = require_date("on_date", on_date)
    return _assign_role_locked(store, registry, user_id, role_id, assigned_on, actor)


def _assign_role_locked(
    store: Store,
    registry: Registry,
    user_id: int,
    role_id: int,
    assigned_on: str,
    actor: str,
) -> Record:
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


@atomic
def revoke_role(
    store: Store,
    registry: Registry,
    user_id: int,
    role_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> Record:
    """Revoke an active assignment, keeping the history row.

    Assignment and last-admin checks run inside the write
    transaction so concurrent revokes cannot strand the plant
    without an active admin.
    """
    revoked_on = require_date("on_date", on_date)
    return _revoke_role_locked(store, registry, user_id, role_id, revoked_on, actor)


def _revoke_role_locked(
    store: Store,
    registry: Registry,
    user_id: int,
    role_id: int,
    revoked_on: str,
    actor: str,
) -> Record:
    user = get_record(store, registry, "user", user_id)
    role = get_record(store, registry, "role", role_id)
    assignment = store.query_one(
        "SELECT * FROM user_roles WHERE user_id = ? AND role_id = ? AND revoked_on = ''",
        (user_id, role_id),
    )
    if assignment is None:
        raise ConflictError(f"user {user['code']} does not hold role {role['code']}")
    if revoked_on < str(assignment["assigned_on"]):
        raise ConflictError("revoked_on cannot precede assigned_on")
    if grants_admin(str(role["permissions"])) and _is_sole_admin(store, user_id):
        raise ConflictError("cannot revoke the last active admin")
    with store.transaction() as conn:
        conn.execute(
            "UPDATE user_roles SET revoked_on = ? WHERE id = ?",
            (revoked_on, assignment["id"]),
        )
        record_audit(
            conn,
            actor=actor,
            action="revoke_role",
            entity="user",
            record_id=user_id,
            detail={"role": role["code"], "role_id": role_id, "on": revoked_on},
        )
    row = store.query_one("SELECT * FROM user_roles WHERE id = ?", (assignment["id"],))
    if row is None:  # pragma: no cover - row was just updated
        raise ConflictError("role assignment vanished after revoke")
    return row


def user_roles(store: Store, user_id: int) -> Records:
    """Active role assignments for a user, oldest first."""
    return store.query(
        "SELECT ur.id AS assignment_id, ur.assigned_on, r.id AS role_id, r.code, "
        "r.name, r.permissions, r.status FROM user_roles ur "
        "JOIN roles r ON r.id = ur.role_id "
        "WHERE ur.user_id = ? AND ur.revoked_on = '' ORDER BY ur.id",
        (user_id,),
    )


def require_permission(store: Store, user_id: int, permission: str) -> None:
    if not authorize(store, user_id, permission):
        raise AuthorizationError(f"user {user_id} lacks permission {permission}")


@atomic
def activate_user(store: Store, registry: Registry, user_id: int, *, actor: str = "cli") -> Record:
    """Activate an invited/suspended user who holds an active role.

    The active-role check and the status transition run inside
    one write transaction, so a concurrent role revoke or retire
    cannot slip between the check and the write.
    """
    user = get_record(store, registry, "user", user_id)
    active_roles = [row for row in user_roles(store, user_id) if row["status"] == "active"]
    if not active_roles:
        raise ConflictError(f"user {user['code']} holds no active role")
    return transition_record(store, registry, "user", user_id, "active", actor=actor)


@atomic
def suspend_user(store: Store, registry: Registry, user_id: int, *, actor: str = "cli") -> Record:
    """Suspend an active user; the last active admin cannot go.

    The sole-admin check and the status transition run inside
    one write transaction, so concurrent suspends of the last
    two admins cannot both pass the check.
    """
    if _is_sole_admin(store, user_id):
        raise ConflictError("cannot suspend the last active admin")
    return transition_record(store, registry, "user", user_id, "suspended", actor=actor)


@atomic
def deactivate_user(
    store: Store, registry: Registry, user_id: int, *, on_date: str, actor: str = "cli"
) -> Record:
    """Deactivate a user and revoke every active role assignment.

    Role revocation and the status transition commit or roll
    back together; the inner transaction supplies the raw
    connection the audit writer needs, as a savepoint.
    """
    revoked_on = require_date("on_date", on_date)
    user = get_record(store, registry, "user", user_id)
    if user["status"] == "deactivated":
        raise ConflictError(f"user {user['code']} is already deactivated")
    if _is_sole_admin(store, user_id):
        raise ConflictError("cannot deactivate the last active admin")
    held = user_roles(store, user_id)
    with store.transaction() as conn:
        conn.execute(
            "UPDATE user_roles SET revoked_on = ? WHERE user_id = ? AND revoked_on = ''",
            (revoked_on, user_id),
        )
        record_audit(
            conn,
            actor=actor,
            action="revoke_all_roles",
            entity="user",
            record_id=user_id,
            detail={"roles": [row["code"] for row in held], "on": revoked_on},
        )
    return transition_record(store, registry, "user", user_id, "deactivated", actor=actor)
