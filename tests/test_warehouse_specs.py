"""Warehouse entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_warehouse import WAREHOUSE_SPECS, register_warehouse
from sortmark.records import create_record, row_int
from sortmark.schema_warehouse import WAREHOUSE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def warehouse_registry() -> SpecRegistry:
    """App registry plus warehouse, exactly once either way."""
    registry = build_registry()
    if "storage-bay" not in registry.names():
        register_warehouse(registry)
    return registry


def warehouse_store(path: Path) -> Store:
    """Store migrated with app migrations plus 51-53, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in WAREHOUSE_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return warehouse_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = warehouse_store(tmp_path / "warehouse.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility, one material and one buyer party."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    buyer = create_record(
        store, registry, "party", {"code": "REPRO", "name": "Repro Ltd", "kind": "buyer"}
    )
    return {
        "facility_id": row_int(facility, "id"),
        "material_id": row_int(material, "id"),
        "party_id": row_int(buyer, "id"),
    }


def seed_bay(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "BAY-1"
) -> dict[str, object]:
    """PET bay, 100-tonne capacity holding 40 tonnes."""
    return create_record(
        store,
        registry,
        "storage-bay",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "label": "PET bay 1",
            "capacity_kg": 100000,
            "current_kg": 40000,
        },
    )


def test_migration_versions_are_51_to_53() -> None:
    assert [version for version, _ in WAREHOUSE_MIGRATIONS] == [51, 52, 53]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in WAREHOUSE_SPECS] == [
        "storage-bay",
        "stockpile",
        "stockpile-survey",
        "inventory-count",
        "count-line",
        "quarantine-hold",
        "bay-movement",
        "loading-slot",
    ]
    assert [spec.table for spec in WAREHOUSE_SPECS] == [
        "storage_bays",
        "stockpiles",
        "stockpile_surveys",
        "inventory_counts",
        "count_lines",
        "quarantine_holds",
        "bay_movements",
        "loading_slots",
    ]


def test_registry_registers_warehouse_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in WAREHOUSE_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in WAREHOUSE_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
