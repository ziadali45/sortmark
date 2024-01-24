"""Fleet entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_fleet import FLEET_SPECS, register_fleet
from sortmark.records import create_record, row_int
from sortmark.schema_fleet import FLEET_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
