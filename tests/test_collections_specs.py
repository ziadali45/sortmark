"""Collections entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_collections import COLLECTIONS_SPECS, register_collections
from sortmark.records import create_record, get_by_code, row_int
from sortmark.schema_collections import COLLECTIONS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def collections_registry() -> SpecRegistry:
    """App registry plus collections, exactly once either way."""
    registry = build_registry()
    if "collection-round" not in registry.names():
        register_collections(registry)
    return registry


def collections_store(path: Path) -> Store:
    """Store migrated with app migrations plus 60-62, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in COLLECTIONS_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return collections_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = collections_store(tmp_path / "collections.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility, one material and one council party."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    council = create_record(
        store, registry, "party", {"code": "CITY", "name": "City Council", "kind": "council"}
    )
    return {
        "facility_id": row_int(facility, "id"),
        "material_id": row_int(material, "id"),
        "party_id": row_int(council, "id"),
    }


def seed_round(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "ROUND-1"
) -> dict[str, object]:
    """Council round planned for four stops and 2,000 kg."""
    return create_record(
        store,
        registry,
        "collection-round",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "material_id": ids["material_id"],
            "round_on": "2027-01-06",
            "driver": "Sam Driver",
            "planned_stops": 4,
            "planned_kg": 2000,
        },
    )


def test_migration_versions_are_60_to_62() -> None:
    assert [version for version, _ in COLLECTIONS_MIGRATIONS] == [60, 61, 62]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in COLLECTIONS_SPECS] == [
        "collection-round",
        "collection-stop",
        "container-asset",
        "container-delivery",
        "missed-collection",
        "collection-crew",
        "round-weighing",
        "service-point",
    ]
    assert [spec.table for spec in COLLECTIONS_SPECS] == [
        "collection_rounds",
        "collection_stops",
        "container_assets",
        "container_deliveries",
        "missed_collections",
        "collection_crews",
        "round_weighings",
        "service_points",
    ]


def test_registry_registers_collections_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in COLLECTIONS_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in COLLECTIONS_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_round_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = create_record(
        store,
        registry,
        "collection-round",
        {
            "code": "round-9",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "round_on": "2027-01-07",
            "driver": "Jo Driver",
        },
    )
    assert round_row["code"] == "ROUND-9"
    assert round_row["material_id"] is None
    assert round_row["vehicle_id"] is None
    assert round_row["planned_stops"] == 0
    assert round_row["status"] == "planned"
    assert get_by_code(store, registry, "collection-round", "ROUND-9")["id"] == round_row["id"]
