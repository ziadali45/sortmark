"""Fire prevention entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_fire import FIRE_SPECS, register_fire
from sortmark.records import create_record, get_by_code, row_int
from sortmark.schema_fire import FIRE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def fire_registry() -> SpecRegistry:
    """App registry plus fire, exactly once either way."""
    registry = build_registry()
    if "fire-zone" not in registry.names():
        register_fire(registry)
    return registry


def fire_store(path: Path) -> Store:
    """Store migrated with app migrations plus 54-56, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in FIRE_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return fire_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = fire_store(tmp_path / "fire.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility and one material."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    return {"facility_id": row_int(facility, "id"), "material_id": row_int(material, "id")}


def seed_zone(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "ZONE-1"
) -> dict[str, object]:
    """High-rated zone, 80-tonne ceiling holding 40 tonnes."""
    return create_record(
        store,
        registry,
        "fire-zone",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "label": "Bale store",
            "risk_rating": "high",
            "area_m2": 900,
            "max_stock_kg": 80000,
            "current_stock_kg": 40000,
        },
    )


def test_migration_versions_are_54_to_56() -> None:
    assert [version for version, _ in FIRE_MIGRATIONS] == [54, 55, 56]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in FIRE_SPECS] == [
        "fire-zone",
        "extinguisher",
        "fire-alarm-test",
        "hydrant-check",
        "thermal-camera",
        "thermal-alarm",
        "hot-load-event",
        "fire-watch",
    ]
    assert [spec.table for spec in FIRE_SPECS] == [
        "fire_zones",
        "extinguishers",
        "fire_alarm_tests",
        "hydrant_checks",
        "thermal_cameras",
        "thermal_alarms",
        "hot_load_events",
        "fire_watches",
    ]


def test_registry_registers_fire_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in FIRE_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in FIRE_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_zone_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    zone = create_record(
        store,
        registry,
        "fire-zone",
        {
            "code": "zone-9",
            "facility_id": ids["facility_id"],
            "label": "Overflow",
            "max_stock_kg": 20000,
        },
    )
    assert zone["code"] == "ZONE-9"
    assert zone["risk_rating"] == "medium"
    assert zone["area_m2"] == 100
    assert zone["current_stock_kg"] == 0
    assert zone["status"] == "active"
    assert get_by_code(store, registry, "fire-zone", "ZONE-9")["id"] == zone["id"]
