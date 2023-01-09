"""Maintenance entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_maintenance import MAINTENANCE_SPECS, register_maintenance
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, list_records
from sortmark.schema_maintenance import MAINTENANCE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def seed_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    equipment = create_record(
        store,
        registry,
        "equipment",
        {
            "code": "BALER1",
            "facility_id": facility["id"],
            "name": "Main baler",
            "kind": "baler",
            "installed_on": "2024-03-01",
        },
    )
    user_values = {
        "code": "ADA",
        "name": "Ada Fitter",
        "email": "ada@example.com",
        "facility_id": facility["id"],
        "status": "active",
    }
    user = create_record(store, registry, "user", user_values)
    supplier = create_record(
        store, registry, "party", {"code": "PARTSCO", "name": "Parts Co", "kind": "supplier"}
    )
    return {
        "facility_id": int(str(facility["id"])),
        "equipment_id": int(str(equipment["id"])),
        "user_id": int(str(user["id"])),
        "supplier_id": int(str(supplier["id"])),
    }


def test_maintenance_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in MAINTENANCE_MIGRATIONS] == [15, 16, 17]
    assert store.migrate(MAINTENANCE_MIGRATIONS) == []
    assert store.applied_migrations()[-3:] == [15, 16, 17]
    tables = store.table_names()
    for table in (
        "maintenance_schedules",
        "spare_parts",
        "work_order_parts",
        "spare_movements",
        "downtime_events",
    ):
        assert table in tables
    columns = {row["name"] for row in store.query("PRAGMA table_info(work_orders)")}
    expected = {"kind", "assigned_user_id", "schedule_id", "due_on", "total_cost_cents"}
    assert expected <= columns
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_maintenance_adds_six_entities(registry: SpecRegistry) -> None:
    assert [(spec.name, spec.table) for spec in MAINTENANCE_SPECS] == [
        ("maintenance-schedule", "maintenance_schedules"),
        ("work-order", "work_orders"),
        ("spare-part", "spare_parts"),
        ("work-order-part", "work_order_parts"),
        ("spare-movement", "spare_movements"),
        ("downtime-event", "downtime_events"),
    ]
    assert registry.names()[-6:] == tuple(spec.name for spec in MAINTENANCE_SPECS)
    with pytest.raises(ValueError, match="duplicate entity spec"):
        register_maintenance(registry)
    assert build_registry().get("work-order").status_field == "status"


def test_schedule_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    schedule = create_record(
        store,
        registry,
        "maintenance-schedule",
        {
            "code": "pm-baler",
            "equipment_id": ids["equipment_id"],
            "title": "Baler service",
            "next_due_on": "2027-01-15",
        },
    )
    assert schedule["code"] == "PM-BALER"
    assert schedule["kind"] == "inspection"
    assert schedule["interval_days"] == 90
    assert schedule["lead_days"] == 7
    assert schedule["last_done_on"] == ""
    assert schedule["estimated_minutes"] == 0
    assert schedule["assigned_user_id"] is None
    assert schedule["status"] == "active"
    schedule_id = int(str(schedule["id"]))
    paused = transition_record(store, registry, "maintenance-schedule", schedule_id, "paused")
    assert paused["status"] == "paused"
    active = transition_record(store, registry, "maintenance-schedule", schedule_id, "active")
    assert active["status"] == "active"
    retired = transition_record(store, registry, "maintenance-schedule", schedule_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "maintenance-schedule", schedule_id, "active")


def test_schedule_rejects_bad_interval_and_missing_equipment(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    with pytest.raises(ValidationError, match="interval_days must be at least 1"):
        create_record(
            store,
            registry,
            "maintenance-schedule",
            {
                "code": "PM-BAD",
                "equipment_id": ids["equipment_id"],
                "title": "Never",
                "interval_days": 0,
                "next_due_on": "2027-01-15",
            },
        )
    with pytest.raises(ValidationError, match="references missing equipment"):
        create_record(
            store,
            registry,
            "maintenance-schedule",
            {
                "code": "PM-BAD2",
                "equipment_id": 999,
                "title": "Ghost",
                "next_due_on": "2027-01-15",
            },
        )
    assert list_records(store, registry, "maintenance-schedule") == []
