"""Fleet entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_fleet import FLEET_SPECS, register_fleet
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_fleet import FLEET_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def fleet_registry() -> SpecRegistry:
    """App registry plus fleet, exactly once either way."""
    registry = build_registry()
    if "fuel-tank" not in registry.names():
        register_fleet(registry)
    return registry


def fleet_store(path: Path) -> Store:
    """Store migrated with app migrations plus 48-50, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in FLEET_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return fleet_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = fleet_store(tmp_path / "fleet.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility, one supplier and one rigid vehicle."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    supplier = create_record(
        store, registry, "party", {"code": "FUELCO", "name": "FuelCo", "kind": "supplier"}
    )
    vehicle = create_record(
        store,
        registry,
        "vehicle",
        {
            "code": "TRUCK1",
            "facility_id": row_int(facility, "id"),
            "kind": "rigid",
            "capacity_kg": 18000,
        },
    )
    return {
        "facility_id": row_int(facility, "id"),
        "party_id": row_int(supplier, "id"),
        "vehicle_id": row_int(vehicle, "id"),
    }


def seed_tank(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "TANK-D1"
) -> dict[str, object]:
    """5000-litre diesel tank holding 2000 litres at 145c per litre."""
    return create_record(
        store,
        registry,
        "fuel-tank",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "fuel_kind": "diesel",
            "capacity_litres": 5000,
            "level_litres": 2000,
            "reorder_litres": 750,
            "last_cost_cents_per_litre": 145,
        },
    )


def test_migration_versions_are_48_to_50() -> None:
    assert [version for version, _ in FLEET_MIGRATIONS] == [48, 49, 50]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in FLEET_SPECS] == [
        "fuel-tank",
        "fuel-delivery",
        "fuel-issue",
        "odometer-reading",
        "vehicle-inspection",
        "tyre-record",
        "fleet-service",
        "driver-check",
    ]
    assert [spec.table for spec in FLEET_SPECS] == [
        "fuel_tanks",
        "fuel_deliveries",
        "fuel_issues",
        "odometer_readings",
        "vehicle_inspections",
        "tyre_records",
        "fleet_services",
        "driver_checks",
    ]


def test_registry_registers_fleet_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in FLEET_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in FLEET_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_tank_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = create_record(
        store,
        registry,
        "fuel-tank",
        {"code": "tank-a1", "facility_id": ids["facility_id"], "fuel_kind": "adblue"},
    )
    assert tank["code"] == "TANK-A1"
    assert tank["capacity_litres"] == 1000
    assert tank["level_litres"] == 0
    assert tank["status"] == "active"
    assert get_by_code(store, registry, "fuel-tank", "TANK-A1")["id"] == tank["id"]


def test_tank_rejects_bad_kind_and_capacity(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {"code": "TANK-X", "facility_id": ids["facility_id"]}
    with pytest.raises(ValidationError):
        create_record(store, registry, "fuel-tank", {**base, "fuel_kind": "hydrogen"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "fuel-tank", {**base, "capacity_litres": 0})
    with pytest.raises(ValidationError):
        create_record(store, registry, "fuel-tank", {**base, "level_litres": -5})
    assert list_records(store, registry, "fuel-tank") == []


def test_fuel_issue_and_odometer_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    issue = create_record(
        store,
        registry,
        "fuel-issue",
        {
            "code": "ISSUE-1",
            "tank_id": row_int(tank, "id"),
            "vehicle_id": ids["vehicle_id"],
            "issued_on": "2027-01-10",
            "litres": 120,
            "odometer_km": 84500,
            "driver_name": "A. Driver",
            "cost_cents": 17400,
        },
    )
    assert issue["status"] == "recorded"
    verified = transition_record(store, registry, "fuel-issue", row_int(issue, "id"), "verified")
    assert verified["status"] == "verified"
    reading = create_record(
        store,
        registry,
        "odometer-reading",
        {
            "code": "ODO-1",
            "vehicle_id": ids["vehicle_id"],
            "read_on": "2027-01-10",
            "odometer_km": 84500,
            "source": "fuel_issue",
        },
    )
    assert reading["status"] == "recorded"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "odometer-reading",
            {
                "code": "ODO-2",
                "vehicle_id": ids["vehicle_id"],
                "read_on": "2027-01-11",
                "odometer_km": 84600,
                "source": "guess",
            },
        )


def test_inspection_tyre_service_driver_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    inspection = create_record(
        store,
        registry,
        "vehicle-inspection",
        {
            "code": "VINSP-1",
            "vehicle_id": ids["vehicle_id"],
            "facility_id": ids["facility_id"],
            "inspected_on": "2027-01-10",
            "inspector": "M. Fitter",
            "checks_total": 25,
        },
    )
    assert inspection["status"] == "planned"
    assert inspection["score_bp"] == 0
    tyre = create_record(
        store,
        registry,
        "tyre-record",
        {
            "code": "TYRE-1",
            "vehicle_id": ids["vehicle_id"],
            "position": "front_left",
            "fitted_on": "2026-09-01",
            "fitted_odometer_km": 70000,
            "tread_mm_x10": 45,
        },
    )
    assert tyre["status"] == "fitted"
    assert tyre["new_tread_mm_x10"] == 80
    service = create_record(
        store,
        registry,
        "fleet-service",
        {
            "code": "SVC-1",
            "vehicle_id": ids["vehicle_id"],
            "kind": "major",
            "due_on": "2027-02-01",
            "due_odometer_km": 90000,
        },
    )
    assert service["status"] == "scheduled"
    assert service["completed_on"] == ""
    check = create_record(
        store,
        registry,
        "driver-check",
        {
            "code": "DRV-1",
            "facility_id": ids["facility_id"],
            "driver_name": "A. Driver",
            "licence_ref": "LIC-123",
            "checked_on": "2027-01-05",
            "licence_expires_on": "2028-03-31",
            "penalty_points": 3,
        },
    )
    assert check["status"] == "valid"
    with pytest.raises(TransitionError):
        update_record(store, registry, "driver-check", row_int(check, "id"), {"status": "expired"})
    with pytest.raises(ConflictError):
        seed_tank(store, registry, ids)
        seed_tank(store, registry, ids)
