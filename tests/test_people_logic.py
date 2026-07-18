"""Role assignment, authorization and activation rule tests."""

import pytest

from sortmark.app import build_registry
from sortmark.people import (
    activate_user,
    active_admin_count,
    assign_role,
    authorize,
    deactivate_user,
    grants_admin,
    parse_permissions,
    require_permission,
    revoke_role,
    suspend_user,
    user_permissions,
    user_roles,
)
from sortmark.people_reports import headcount_by_role, headcount_by_status, users_without_role
from sortmark.records import create_record, transition_record
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.store import Registry, Store
from sortmark.validation import (
    AuthorizationError,
    ConflictError,
    TransitionError,
    ValidationError,
)


def seed(store: Store) -> tuple[Registry, dict[str, int]]:
    registry = build_registry()
    store.migrate(PEOPLE_MIGRATIONS)
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    ids = {"facility_id": int(str(facility["id"]))}
    for code, permissions in (
        ("ADMIN", "user.admin,report.view"),
        ("SUP", "shift.roster,gate.issue"),
        ("OPER", "load.accept,bale.grade"),
        ("ROOT", "*"),
    ):
        role = create_record(
            store,
            registry,
            "role",
            {"code": code, "name": code.title(), "permissions": permissions},
        )
        ids[f"{code.lower()}_role"] = int(str(role["id"]))
    for code in ("U1", "U2", "U3"):
        user = create_record(
            store,
            registry,
            "user",
            {
                "code": code,
                "name": f"User {code}",
                "email": f"{code.lower()}@example.com",
                "facility_id": ids["facility_id"],
            },
        )
        ids[code.lower()] = int(str(user["id"]))
    return registry, ids


def test_parse_permissions_and_grants_admin() -> None:
    assert parse_permissions("") == ()
    assert parse_permissions("gate.issue, shift.roster") == ("gate.issue", "shift.roster")
    assert grants_admin("report.view,user.admin") is True
    assert grants_admin("*") is True
    assert grants_admin("user.adminx") is False
    assert grants_admin("") is False


def test_assign_role_records_assignment_and_audit(store: Store) -> None:
    registry, ids = seed(store)
    row = assign_role(store, registry, ids["u1"], ids["sup_role"], on_date="2026-12-20")
    assert row["user_id"] == ids["u1"]
    assert row["role_id"] == ids["sup_role"]
    assert row["assigned_on"] == "2026-12-20"
    assert row["revoked_on"] == ""
    roles = user_roles(store, ids["u1"])
    assert [role["code"] for role in roles] == ["SUP"]
    assert roles[0]["permissions"] == "shift.roster,gate.issue"
    audit = store.query(
        "SELECT action FROM audit_log WHERE entity = 'user' AND record_id = ?",
        (ids["u1"],),
    )
    assert [row["action"] for row in audit] == ["create", "assign_role"]


def test_assign_role_conflicts(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    with pytest.raises(ConflictError, match="already holds role OPER"):
        assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-21")
    transition_record(store, registry, "role", ids["sup_role"], "retired")
    with pytest.raises(ConflictError, match="role SUP is not active"):
        assign_role(store, registry, ids["u1"], ids["sup_role"], on_date="2026-12-21")
    transition_record(store, registry, "user", ids["u2"], "deactivated")
    with pytest.raises(ConflictError, match="user U2 is deactivated"):
        assign_role(store, registry, ids["u2"], ids["oper_role"], on_date="2026-12-21")
    with pytest.raises(ValidationError, match="on_date must be an ISO date"):
        assign_role(store, registry, ids["u1"], ids["admin_role"], on_date="20-12-2026")


def test_revoke_role_keeps_history_and_allows_reassign(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    with pytest.raises(ConflictError, match="revoked_on cannot precede"):
        revoke_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-19")
    row = revoke_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-22")
    assert row["revoked_on"] == "2026-12-22"
    assert user_roles(store, ids["u1"]) == []
    with pytest.raises(ConflictError, match="does not hold role OPER"):
        revoke_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-23")
    again = assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-24")
    assert again["assigned_on"] == "2026-12-24"
    history = store.query(
        "SELECT assigned_on, revoked_on FROM user_roles WHERE user_id = ? ORDER BY id",
        (ids["u1"],),
    )
    assert history == [
        {"assigned_on": "2026-12-20", "revoked_on": "2026-12-22"},
        {"assigned_on": "2026-12-24", "revoked_on": ""},
    ]


def test_user_permissions_union_of_active_roles(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["sup_role"], on_date="2026-12-20")
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    assert user_permissions(store, ids["u1"]) == frozenset(
        {"shift.roster", "gate.issue", "load.accept", "bale.grade"}
    )
    revoke_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-21")
    assert user_permissions(store, ids["u1"]) == frozenset({"shift.roster", "gate.issue"})
    transition_record(store, registry, "role", ids["sup_role"], "retired")
    assert user_permissions(store, ids["u1"]) == frozenset()
    assert user_permissions(store, ids["u2"]) == frozenset()


def test_authorize_requires_active_user(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["sup_role"], on_date="2026-12-20")
    assert authorize(store, ids["u1"], "gate.issue") is False  # still invited
    activate_user(store, registry, ids["u1"])
    assert authorize(store, ids["u1"], "gate.issue") is True
    assert authorize(store, ids["u1"], "invoice.issue") is False
    suspend_user(store, registry, ids["u1"])
    assert authorize(store, ids["u1"], "gate.issue") is False
    activate_user(store, registry, ids["u1"])
    assert authorize(store, ids["u1"], "shift.roster") is True
    assert authorize(store, 9999, "gate.issue") is False


def test_authorize_wildcard_role(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u3"], ids["root_role"], on_date="2026-12-20")
    activate_user(store, registry, ids["u3"])
    assert authorize(store, ids["u3"], "user.admin") is True
    assert authorize(store, ids["u3"], "anything.at.all") is True
    require_permission(store, ids["u3"], "gate.revoke")


def test_require_permission_raises_typed_error(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    activate_user(store, registry, ids["u1"])
    require_permission(store, ids["u1"], "load.accept")
    with pytest.raises(AuthorizationError) as caught:
        require_permission(store, ids["u1"], "user.admin")
    assert caught.value.code == "not_authorized"
    assert "lacks permission user.admin" in caught.value.message


def test_activate_user_requires_active_role(store: Store) -> None:
    registry, ids = seed(store)
    with pytest.raises(ConflictError, match="holds no active role"):
        activate_user(store, registry, ids["u1"])
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    transition_record(store, registry, "role", ids["oper_role"], "retired")
    with pytest.raises(ConflictError, match="holds no active role"):
        activate_user(store, registry, ids["u1"])
    transition_record(store, registry, "role", ids["oper_role"], "active")
    assert activate_user(store, registry, ids["u1"])["status"] == "active"
    with pytest.raises(TransitionError, match="active -> active"):
        activate_user(store, registry, ids["u1"])


def test_activate_and_suspend_leave_exact_status_on_failure(store: Store) -> None:
    registry, ids = seed(store)
    with pytest.raises(ConflictError, match="holds no active role"):
        activate_user(store, registry, ids["u1"])
    row = store.query_one("SELECT code, status FROM users WHERE id = ?", (ids["u1"],))
    assert row == {"code": "U1", "status": "invited"}
    make_admin(store, registry, ids, "u1")
    with pytest.raises(ConflictError, match="last active admin"):
        suspend_user(store, registry, ids["u1"])
    row = store.query_one("SELECT code, status FROM users WHERE id = ?", (ids["u1"],))
    assert row == {"code": "U1", "status": "active"}
    assert active_admin_count(store) == 1


def make_admin(store: Store, registry: Registry, ids: dict[str, int], user: str) -> None:
    assign_role(store, registry, ids[user], ids["admin_role"], on_date="2026-12-20")
    activate_user(store, registry, ids[user])


def test_last_active_admin_is_protected(store: Store) -> None:
    registry, ids = seed(store)
    assert active_admin_count(store) == 0
    make_admin(store, registry, ids, "u1")
    assert active_admin_count(store) == 1
    with pytest.raises(ConflictError, match="last active admin"):
        revoke_role(store, registry, ids["u1"], ids["admin_role"], on_date="2026-12-21")
    with pytest.raises(ConflictError, match="last active admin"):
        suspend_user(store, registry, ids["u1"])
    with pytest.raises(ConflictError, match="last active admin"):
        deactivate_user(store, registry, ids["u1"], on_date="2026-12-21")
    make_admin(store, registry, ids, "u2")
    assert active_admin_count(store) == 2
    revoke_role(store, registry, ids["u1"], ids["admin_role"], on_date="2026-12-22")
    assert active_admin_count(store) == 1
    assert authorize(store, ids["u1"], "user.admin") is False
    assert authorize(store, ids["u2"], "user.admin") is True


def test_wildcard_holder_counts_as_admin(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u3"], ids["root_role"], on_date="2026-12-20")
    assert active_admin_count(store) == 0  # invited, not active yet
    activate_user(store, registry, ids["u3"])
    assert active_admin_count(store) == 1
    with pytest.raises(ConflictError, match="last active admin"):
        suspend_user(store, registry, ids["u3"])


def test_deactivate_revokes_all_roles_and_rehire(store: Store) -> None:
    registry, ids = seed(store)
    assign_role(store, registry, ids["u1"], ids["sup_role"], on_date="2026-12-20")
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2026-12-20")
    activate_user(store, registry, ids["u1"])
    user = deactivate_user(store, registry, ids["u1"], on_date="2026-12-25")
    assert user["status"] == "deactivated"
    assert user_roles(store, ids["u1"]) == []
    history = store.query(
        "SELECT revoked_on FROM user_roles WHERE user_id = ? ORDER BY id", (ids["u1"],)
    )
    assert history == [{"revoked_on": "2026-12-25"}, {"revoked_on": "2026-12-25"}]
    with pytest.raises(ConflictError, match="already deactivated"):
        deactivate_user(store, registry, ids["u1"], on_date="2026-12-26")
    transition_record(store, registry, "user", ids["u1"], "invited")
    assign_role(store, registry, ids["u1"], ids["oper_role"], on_date="2027-01-05")
    assert activate_user(store, registry, ids["u1"])["status"] == "active"
    assert authorize(store, ids["u1"], "load.accept") is True
    assert authorize(store, ids["u1"], "gate.issue") is False


def test_headcount_reports(store: Store) -> None:
    registry, ids = seed(store)
    make_admin(store, registry, ids, "u1")
    assign_role(store, registry, ids["u2"], ids["oper_role"], on_date="2026-12-20")
    assign_role(store, registry, ids["u3"], ids["oper_role"], on_date="2026-12-20")
    activate_user(store, registry, ids["u3"])
    by_role = {row["role_code"]: row for row in headcount_by_role(store)}
    assert by_role["ADMIN"]["assigned_users"] == 1
    assert by_role["ADMIN"]["active_users"] == 1
    assert by_role["OPER"]["assigned_users"] == 2
    assert by_role["OPER"]["active_users"] == 1
    assert by_role["SUP"]["assigned_users"] == 0
    assert by_role["SUP"]["active_users"] == 0
    assert headcount_by_status(store) == [
        {"status": "active", "users": 2},
        {"status": "invited", "users": 1},
    ]
    assert headcount_by_status(store, ids["facility_id"]) == headcount_by_status(store)
    assert headcount_by_status(store, 9999) == []
    assert users_without_role(store) == []
    revoke_role(store, registry, ids["u2"], ids["oper_role"], on_date="2026-12-21")
    assert [row["code"] for row in users_without_role(store)] == ["U2"]
