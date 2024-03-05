"""Warehouse entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_warehouse import WAREHOUSE_SPECS, register_warehouse
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_warehouse import WAREHOUSE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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


def test_bay_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = create_record(
        store,
        registry,
        "storage-bay",
        {
            "code": "bay-9",
            "facility_id": ids["facility_id"],
            "label": "Overflow bay",
            "capacity_kg": 50000,
        },
    )
    assert bay["code"] == "BAY-9"
    assert bay["material_id"] is None
    assert bay["current_kg"] == 0
    assert bay["status"] == "active"
    assert get_by_code(store, registry, "storage-bay", "BAY-9")["id"] == bay["id"]


def test_bay_rejects_negative_weights(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {"code": "BAY-X", "facility_id": ids["facility_id"], "label": "Bad bay"}
    with pytest.raises(ValidationError):
        create_record(store, registry, "storage-bay", {**base, "capacity_kg": -1})
    with pytest.raises(ValidationError):
        create_record(
            store, registry, "storage-bay", {**base, "capacity_kg": 1000, "current_kg": -5}
        )
    assert list_records(store, registry, "storage-bay") == []


def seed_stockpile(
    store: Store, registry: SpecRegistry, ids: dict[str, int], bay_id: int
) -> dict[str, object]:
    """PET pile surveyed at 80.0 m3 and 500 kg/m3: 40000 kg."""
    return create_record(
        store,
        registry,
        "stockpile",
        {
            "code": "PILE-1",
            "bay_id": bay_id,
            "material_id": ids["material_id"],
            "formed_on": "2027-01-02",
            "volume_m3_x10": 800,
            "density_kg_per_m3": 500,
            "estimated_kg": 40000,
        },
    )


def test_stockpile_and_survey_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    pile = seed_stockpile(store, registry, ids, row_int(bay, "id"))
    assert pile["status"] == "building"
    ready = transition_record(store, registry, "stockpile", row_int(pile, "id"), "ready")
    assert ready["status"] == "ready"
    survey = create_record(
        store,
        registry,
        "stockpile-survey",
        {
            "code": "SURV-1",
            "stockpile_id": row_int(pile, "id"),
            "surveyed_on": "2027-01-09",
            "surveyor": "Yard lead",
            "volume_m3_x10": 760,
            "density_kg_per_m3": 500,
            "estimated_kg": 38000,
            "variance_kg": -2000,
        },
    )
    assert survey["status"] == "recorded"
    assert survey["variance_kg"] == -2000
    with pytest.raises(TransitionError):
        update_record(store, registry, "stockpile", row_int(pile, "id"), {"status": "depleted"})


def test_count_hold_movement_slot_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    count = create_record(
        store,
        registry,
        "inventory-count",
        {
            "code": "COUNT-1",
            "facility_id": ids["facility_id"],
            "counted_on": "2027-01-31",
            "counter": "Stock team",
        },
    )
    assert count["status"] == "planned"
    line = create_record(
        store,
        registry,
        "count-line",
        {
            "code": "COUNT-1-1",
            "count_id": row_int(count, "id"),
            "bay_id": row_int(bay, "id"),
            "book_kg": 40000,
            "counted_kg": 38500,
            "variance_kg": -1500,
            "unit_value_cents_per_tonne": 12000,
            "variance_cents": -18000,
        },
    )
    assert line["variance_cents"] == -18000
    hold = create_record(
        store,
        registry,
        "quarantine-hold",
        {
            "code": "HOLD-1",
            "facility_id": ids["facility_id"],
            "bay_id": row_int(bay, "id"),
            "material_id": ids["material_id"],
            "reason": "moisture",
            "held_on": "2027-01-12",
            "quantity_kg": 2500,
            "held_by": "QA lead",
        },
    )
    assert hold["status"] == "held"
    assert hold["released_on"] == ""
    movement = create_record(
        store,
        registry,
        "bay-movement",
        {
            "code": "MOVE-1",
            "to_bay_id": row_int(bay, "id"),
            "material_id": ids["material_id"],
            "moved_on": "2027-01-12",
            "quantity_kg": 5000,
            "moved_by": "Forklift 2",
        },
    )
    assert movement["from_bay_id"] is None
    assert movement["status"] == "recorded"
    slot = create_record(
        store,
        registry,
        "loading-slot",
        {
            "code": "SLOT-1",
            "bay_id": row_int(bay, "id"),
            "party_id": ids["party_id"],
            "slot_on": "2027-01-15",
            "start_minute": 540,
            "capacity_kg": 24000,
        },
    )
    assert slot["status"] == "open"
    assert slot["duration_minutes"] == 60
    with pytest.raises(ConflictError):
        seed_bay(store, registry, ids)
