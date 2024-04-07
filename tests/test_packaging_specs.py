"""Packaging entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_packaging import PACKAGING_SPECS, register_packaging
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_packaging import PACKAGING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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


def test_item_rejects_bad_kind_and_negative_stock(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {"code": "ITEM-X", "facility_id": ids["facility_id"], "label": "Bad"}
    with pytest.raises(ValidationError):
        create_record(store, registry, "packaging-item", {**base, "on_hand": -1})
    with pytest.raises(ValidationError):
        create_record(store, registry, "packaging-item", {**base, "kind": "tape"})
    assert list_records(store, registry, "packaging-item") == []


def test_batch_usage_and_pool_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_item(store, registry, ids)
    batch = create_record(
        store,
        registry,
        "packaging-batch",
        {
            "code": "BATCH-1",
            "item_id": row_int(item, "id"),
            "party_id": ids["party_id"],
            "received_on": "2027-01-02",
            "quantity": 50,
            "quantity_remaining": 50,
            "unit_cost_cents": 1200,
        },
    )
    assert batch["status"] == "available"
    assert batch["expires_on"] == ""
    usage = create_record(
        store,
        registry,
        "packaging-usage",
        {
            "code": "USE-1",
            "item_id": row_int(item, "id"),
            "material_id": ids["material_id"],
            "used_on": "2027-01-03",
            "quantity": 5,
            "bales_produced": 40,
        },
    )
    assert usage["status"] == "recorded"
    assert usage["waste_quantity"] == 0
    pool = create_record(
        store,
        registry,
        "pallet-pool",
        {
            "code": "POOL-1",
            "facility_id": ids["facility_id"],
            "label": "Euro pallets",
            "on_hand": 100,
            "deposit_cents": 1500,
        },
    )
    assert pool["damaged"] == 0
    assert pool["party_id"] is None
    with pytest.raises(TransitionError):
        update_record(
            store, registry, "packaging-batch", row_int(batch, "id"), {"status": "expired"}
        )


def test_label_wrap_count_return_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_item(store, registry, ids)
    labels = create_record(
        store,
        registry,
        "label-batch",
        {
            "code": "LBL-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "printed_on": "2027-01-02",
            "labels_printed": 500,
        },
    )
    assert labels["status"] == "open"
    assert labels["labels_used"] == 0
    check = create_record(
        store,
        registry,
        "wrap-check",
        {
            "code": "WRAP-1",
            "facility_id": ids["facility_id"],
            "checked_on": "2027-01-03",
            "checker": "QA lead",
            "layers": 4,
            "required_layers": 4,
            "tension_bp": 8000,
        },
    )
    assert check["result"] == "pass"
    assert check["bale_id"] is None
    count = create_record(
        store,
        registry,
        "packaging-count",
        {
            "code": "PCNT-1",
            "item_id": row_int(item, "id"),
            "counted_on": "2027-01-31",
            "counter": "Stock team",
        },
    )
    assert count["status"] == "planned"
    ret = create_record(
        store,
        registry,
        "supplier-return",
        {
            "code": "RET-1",
            "item_id": row_int(item, "id"),
            "party_id": ids["party_id"],
            "returned_on": "2027-01-10",
            "quantity": 3,
            "reason": "torn rolls",
        },
    )
    assert ret["status"] == "raised"
    assert ret["credit_cents"] == 0
    collected = transition_record(
        store, registry, "supplier-return", row_int(ret, "id"), "collected"
    )
    assert collected["status"] == "collected"
    with pytest.raises(ConflictError):
        seed_item(store, registry, ids)
