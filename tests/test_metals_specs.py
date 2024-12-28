"""Metals entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_metals import METALS_SPECS
from sortmark.errors import TransitionError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_metals import METALS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "metals.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "metal-source",
        {
            "code": "SRC-1",
            "facility_id": facility_id,
            "label": "Demolition contractor",
            "kind": "demolition",
            "contracted_kg_per_month": 120000,
            "expected_ferrous_bp": 6200,
        },
    )


def seed_lot(
    store: Store, registry: SpecRegistry, facility_id: int, source_id: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "metal-lot",
        {
            "code": "LOT-1",
            "facility_id": facility_id,
            "metal_source_id": source_id,
            "label": "Structural steel",
            "metal_type": "steel",
            "received_on": "2026-03-02",
            "gross_kg": 10000,
            "moisture_bp": 400,
            "contamination_bp": 200,
            "ferrous_bp": 6200,
            "price_cents_per_kg": 20,
        },
    )


def test_metals_specs_registered_with_migrations(store: Store) -> None:
    registry = build_registry()
    assert [spec.name for spec in METALS_SPECS] == [
        "metal-source",
        "metal-lot",
        "magnet-separation-run",
        "eddy-current-run",
        "metal-grade",
        "shear-order",
        "metal-bale",
        "metal-target",
    ]
    for spec in METALS_SPECS:
        assert registry.get(spec.name).table == spec.table
    assert [version for version, _ in METALS_MIGRATIONS] == [84, 85, 86]
    versions = [version for version, _ in all_migrations()]
    assert versions[-3:] == [84, 85, 86]
    assert versions == sorted(set(versions))
    assert store.applied_migrations()[-3:] == [84, 85, 86]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_source_and_lot_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source = seed_source(store, registry, facility_id)
    assert source["status"] == "active"
    assert source["party_id"] is None
    assert row_int(source, "contracted_kg_per_month") == 120000
    suspended = transition_record(
        store, registry, "metal-source", row_int(source, "id"), "suspended"
    )
    assert suspended["status"] == "suspended"
    lot = seed_lot(store, registry, facility_id, row_int(source, "id"))
    assert lot["status"] == "received"
    assert row_int(lot, "total_cents") == 0
    assert get_by_code(store, registry, "metal-lot", "LOT-1")["label"] == "Structural steel"
    for target in ("accepted", "separated", "processed"):
        moved = transition_record(store, registry, "metal-lot", row_int(lot, "id"), target)
        assert moved["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "metal-lot", row_int(lot, "id"), "accepted")
    assert [row["code"] for row in list_records(store, registry, "metal-lot")] == ["LOT-1"]
