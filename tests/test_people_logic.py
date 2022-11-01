"""Role assignment, authorization and activation rule tests."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_people import register_people
from sortmark.errors import AuthorizationError, ConflictError, TransitionError, ValidationError
from sortmark.people import (
    activate_user,
    assign_role,
    authorize,
    grants_admin,
    parse_permissions,
    require_permission,
    revoke_role,
    suspend_user,
    user_permissions,
    user_roles,
)
from sortmark.records import create_record
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def seed(store: Store) -> tuple[SpecRegistry, dict[str, int]]:
    registry = build_registry()
    register_people(registry)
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
