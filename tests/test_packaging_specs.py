"""Packaging entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_packaging import PACKAGING_SPECS, register_packaging
from sortmark.records import create_record, get_by_code, row_int
from sortmark.schema_packaging import PACKAGING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def packaging_registry() -> SpecRegistry:
    """App registry plus packaging, exactly once either way."""
    registry = build_registry()
    if "packaging-item" not in registry.names():
        register_packaging(registry)
    return registry


def packaging_store(path: Path) -> Store:
    """Store migrated with app migrations plus 57-59, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in PACKAGING_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return packaging_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = packaging_store(tmp_path / "packaging.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility, one material and one supplier party."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    supplier = create_record(
        store, registry, "party", {"code": "WRAPCO", "name": "Wrap Co", "kind": "supplier"}
    )
    return {
        "facility_id": row_int(facility, "id"),
        "material_id": row_int(material, "id"),
        "party_id": row_int(supplier, "id"),
    }


def seed_item(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "FILM-1"
) -> dict[str, object]:
    """Stretch film, reorder at 10 rolls."""
    return create_record(
        store,
        registry,
        "packaging-item",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "label": "Stretch film 500mm",
            "kind": "film",
            "unit": "roll",
            "reorder_level": 10,
        },
    )


def test_migration_versions_are_57_to_59() -> None:
    assert [version for version, _ in PACKAGING_MIGRATIONS] == [57, 58, 59]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in PACKAGING_SPECS] == [
        "packaging-item",
        "packaging-batch",
        "packaging-usage",
        "pallet-pool",
        "label-batch",
        "wrap-check",
        "packaging-count",
        "supplier-return",
    ]
    assert [spec.table for spec in PACKAGING_SPECS] == [
        "packaging_items",
        "packaging_batches",
        "packaging_usages",
        "pallet_pools",
        "label_batches",
        "wrap_checks",
        "packaging_counts",
        "supplier_returns",
    ]


def test_registry_registers_packaging_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in PACKAGING_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in PACKAGING_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_item_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = create_record(
        store,
        registry,
        "packaging-item",
        {"code": "wire-9", "facility_id": ids["facility_id"], "label": "Baling wire"},
    )
    assert item["code"] == "WIRE-9"
    assert item["kind"] == "film"
    assert item["unit"] == "roll"
    assert item["on_hand"] == 0
    assert item["status"] == "active"
    assert get_by_code(store, registry, "packaging-item", "WIRE-9")["id"] == item["id"]
