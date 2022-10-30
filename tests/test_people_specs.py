"""People entity specs, schema migrations and record-engine wiring."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_people import PEOPLE_SPECS, register_people
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_by_code
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record


def people_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    register_people(registry)
    assert store.migrate(PEOPLE_MIGRATIONS) == [8, 9]
    return registry


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    return int(str(facility["id"]))


def seed_user(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "user",
        {
            "code": "U1",
            "name": "Amira Hassan",
            "email": "Amira@Example.COM",
            "facility_id": facility_id,
        },
    )


def test_people_migrations_apply_once(store: Store) -> None:
    registry = people_registry(store)
    assert store.migrate(PEOPLE_MIGRATIONS) == []
    tables = set(store.table_names())
    assert {
        "roles",
        "users",
        "user_roles",
        "shifts",
        "gate_passes",
        "vehicles",
        "visitors",
        "gate_movements",
    } <= tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
    assert registry.names()[-6:] == ("role", "user", "shift", "gate-pass", "vehicle", "visitor")


def test_people_specs_tables_and_references() -> None:
    assert [(spec.name, spec.table) for spec in PEOPLE_SPECS] == [
        ("role", "roles"),
        ("user", "users"),
        ("shift", "shifts"),
        ("gate-pass", "gate_passes"),
        ("vehicle", "vehicles"),
        ("visitor", "visitors"),
    ]
    by_name = {spec.name: spec for spec in PEOPLE_SPECS}
    assert by_name["user"].field("facility_id").reference == "facility"
    assert by_name["shift"].field("user_id").reference == "user"
    assert by_name["shift"].field("line_id").reference == "line"
    assert by_name["gate-pass"].field("party_id").reference == "party"
    assert by_name["gate-pass"].field("user_id").reference == "user"
    assert by_name["vehicle"].field("party_id").reference == "party"
    assert by_name["visitor"].field("host_user_id").reference == "user"
    for spec in PEOPLE_SPECS:
        assert spec.status_field == "status"
        assert spec.code_field == "code"


def test_register_people_twice_conflicts(store: Store) -> None:
    registry = people_registry(store)
    with pytest.raises(ValueError, match="duplicate entity spec role"):
        register_people(registry)


def test_role_permissions_are_cleaned_data(store: Store) -> None:
    registry = people_registry(store)
    role = create_record(
        store,
        registry,
        "role",
        {
            "code": "sup",
            "name": "Supervisor",
            "permissions": " gate.issue , shift.roster ,gate.issue ",
        },
    )
    assert role["code"] == "SUP"
    assert role["permissions"] == "gate.issue,shift.roster"
    assert role["description"] == ""
    assert role["status"] == "active"
    empty = create_record(store, registry, "role", {"code": "OBS", "name": "Observer"})
    assert empty["permissions"] == ""
    wild = create_record(
        store, registry, "role", {"code": "ROOT", "name": "Root", "permissions": "*"}
    )
    assert wild["permissions"] == "*"


def test_role_unknown_permission_rejected(store: Store) -> None:
    registry = people_registry(store)
    with pytest.raises(ValidationError, match="unknown permission"):
        create_record(
            store,
            registry,
            "role",
            {"code": "BAD", "name": "Bad", "permissions": "gate.issue,fly.to.moon"},
        )
    role = create_record(store, registry, "role", {"code": "OPS", "name": "Ops"})
    with pytest.raises(ValidationError, match="unknown permission"):
        update_record(store, registry, "role", int(str(role["id"])), {"permissions": "nope"})
    updated = update_record(
        store, registry, "role", int(str(role["id"])), {"permissions": "report.view"}
    )
    assert updated["permissions"] == "report.view"


def test_user_defaults_and_email_cleaning(store: Store) -> None:
    registry = people_registry(store)
    facility_id = seed_facility(store, registry)
    user = seed_user(store, registry, facility_id)
    assert user["status"] == "invited"
    assert user["email"] == "amira@example.com"
    assert user["job_title"] == ""
    assert user["facility_id"] == facility_id
    assert get_by_code(store, registry, "user", "u1")["id"] == user["id"]


@pytest.mark.parametrize("email", ["plain", "a@b", "@example.com", "a@.com", ""])
def test_user_bad_email_rejected(store: Store, email: str) -> None:
    registry = people_registry(store)
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "user",
            {"code": "U9", "name": "X", "email": email, "facility_id": facility_id},
        )


def test_user_missing_facility_and_duplicate_code(store: Store) -> None:
    registry = people_registry(store)
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError, match="references missing facility"):
        create_record(
            store,
            registry,
            "user",
            {"code": "U2", "name": "X", "email": "x@example.com", "facility_id": 999},
        )
    seed_user(store, registry, facility_id)
    with pytest.raises(ConflictError):
        seed_user(store, registry, facility_id)


def test_shift_defaults_and_minute_bounds(store: Store) -> None:
    registry = people_registry(store)
    facility_id = seed_facility(store, registry)
    user = seed_user(store, registry, facility_id)
    shift = create_record(
        store,
        registry,
        "shift",
        {
            "code": "S1",
            "user_id": int(str(user["id"])),
            "facility_id": facility_id,
            "shift_date": "2026-12-28",
            "start_minute": 360,
            "end_minute": 840,
        },
    )
    assert shift["status"] == "scheduled"
    assert shift["kind"] == "early"
    assert shift["break_minutes"] == 0
    assert shift["line_id"] is None
    for field, value in (("start_minute", 1440), ("end_minute", -1), ("break_minutes", -5)):
        values = {
            "code": "S2",
            "user_id": int(str(user["id"])),
            "facility_id": facility_id,
            "shift_date": "2026-12-29",
            "start_minute": 360,
            "end_minute": 840,
            field: value,
        }
        with pytest.raises(ValidationError):
            create_record(store, registry, "shift", values)
    with pytest.raises(ValidationError, match="kind must be one of"):
        create_record(
            store,
            registry,
            "shift",
            {
                "code": "S3",
                "user_id": int(str(user["id"])),
                "facility_id": facility_id,
                "shift_date": "2026-12-29",
                "start_minute": 360,
                "end_minute": 840,
                "kind": "graveyard",
            },
        )
