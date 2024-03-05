"""Maintenance entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_maintenance import MAINTENANCE_SPECS, register_maintenance
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, list_records
from sortmark.schema_maintenance import MAINTENANCE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
    }
    user = create_record(store, registry, "user", user_values)
    user = transition_record(store, registry, "user", int(str(user["id"])), "active")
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
    assert [v for v in store.applied_migrations() if v in (15, 16, 17)] == [15, 16, 17]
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
    names = registry.names()
    start = names.index("maintenance-schedule")
    assert names[start : start + 6] == tuple(spec.name for spec in MAINTENANCE_SPECS)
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


def make_work_order(store: Store, registry: SpecRegistry, equipment_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "work-order",
        {
            "code": "WO-1",
            "equipment_id": equipment_id,
            "title": "Replace ram seal",
            "opened_on": "2026-12-25",
        },
    )


def test_work_order_defaults_lifecycle_and_status_guard(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    order = make_work_order(store, registry, ids["equipment_id"])
    assert order["kind"] == "corrective"
    assert order["priority"] == "normal"
    assert order["status"] == "open"
    assert order["due_on"] == ""
    assert order["closed_on"] == ""
    assert order["labour_cost_cents"] == 0
    assert order["parts_cost_cents"] == 0
    assert order["total_cost_cents"] == 0
    assert order["assigned_user_id"] is None
    order_id = int(str(order["id"]))
    with pytest.raises(TransitionError, match="status changes via transition"):
        update_record(store, registry, "work-order", order_id, {"status": "done"})
    with pytest.raises(TransitionError):
        transition_record(store, registry, "work-order", order_id, "done")
    transition_record(store, registry, "work-order", order_id, "in_progress")
    held = transition_record(store, registry, "work-order", order_id, "on_hold")
    assert held["status"] == "on_hold"
    transition_record(store, registry, "work-order", order_id, "in_progress")
    done = transition_record(store, registry, "work-order", order_id, "done")
    assert done["status"] == "done"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "work-order", order_id, "open")
    with pytest.raises(ValidationError, match="priority must be one of"):
        create_record(
            store,
            registry,
            "work-order",
            {
                "code": "WO-BAD",
                "equipment_id": ids["equipment_id"],
                "title": "Bad priority",
                "priority": "whenever",
                "opened_on": "2026-12-25",
            },
        )


def make_spare(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "spare-part",
        {
            "code": "BRG-6205",
            "facility_id": ids["facility_id"],
            "name": "Bearing 6205",
            "category": "bearing",
            "stock_qty": 4,
            "reorder_point": 2,
            "reorder_qty": 6,
            "unit_cost_cents": 1850,
            "supplier_id": ids["supplier_id"],
            "bin_location": "A3",
        },
    )


def test_spare_part_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare = make_spare(store, registry, ids)
    assert spare["unit"] == "each"
    assert spare["lead_time_days"] == 0
    assert spare["status"] == "active"
    spare_id = int(str(spare["id"]))
    transition_record(store, registry, "spare-part", spare_id, "quarantined")
    transition_record(store, registry, "spare-part", spare_id, "active")
    obsolete = transition_record(store, registry, "spare-part", spare_id, "obsolete")
    assert obsolete["status"] == "obsolete"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "spare-part", spare_id, "active")
    with pytest.raises(ValidationError, match="stock_qty must be at least 0"):
        create_record(
            store,
            registry,
            "spare-part",
            {"code": "NEG1", "facility_id": ids["facility_id"], "name": "Neg", "stock_qty": -1},
        )


def test_part_line_movement_and_downtime_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    order = make_work_order(store, registry, ids["equipment_id"])
    spare = make_spare(store, registry, ids)
    line = create_record(
        store,
        registry,
        "work-order-part",
        {
            "code": "WOP-1",
            "work_order_id": order["id"],
            "spare_part_id": spare["id"],
            "qty": 2,
            "unit_cost_cents": 1850,
            "line_cost_cents": 3700,
            "issued_on": "2026-12-25",
        },
    )
    assert line["returned_qty"] == 0
    assert line["returned_on"] == ""
    assert line["status"] == "issued"
    movement = create_record(
        store,
        registry,
        "spare-movement",
        {
            "code": "MOV-1",
            "spare_part_id": spare["id"],
            "work_order_id": order["id"],
            "kind": "issue",
            "qty_delta": -2,
            "balance_after": 2,
            "unit_cost_cents": 1850,
            "value_cents": -3700,
            "occurred_on": "2026-12-25",
        },
    )
    assert movement["status"] == "recorded"
    assert movement["reference"] == ""
    downtime = create_record(
        store,
        registry,
        "downtime-event",
        {
            "code": "DT-1",
            "equipment_id": ids["equipment_id"],
            "work_order_id": order["id"],
            "occurred_on": "2026-12-25",
            "start_minute": 600,
            "duration_minutes": 95,
            "planned_minutes": 960,
            "lost_kg": 4200,
        },
    )
    assert downtime["kind"] == "unplanned"
    assert downtime["cause"] == "other"
    assert downtime["status"] == "recorded"
    with pytest.raises(ValidationError, match="start_minute must be at most 1439"):
        create_record(
            store,
            registry,
            "downtime-event",
            {
                "code": "DT-BAD",
                "equipment_id": ids["equipment_id"],
                "occurred_on": "2026-12-25",
                "start_minute": 1440,
            },
        )
