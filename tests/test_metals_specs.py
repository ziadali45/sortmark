"""Metals entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_metals import METALS_SPECS
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_metals import METALS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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


def test_run_grade_and_shear_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = row_int(seed_source(store, registry, facility_id), "id")
    lot_id = row_int(seed_lot(store, registry, facility_id, source_id), "id")
    magnet = create_record(
        store,
        registry,
        "magnet-separation-run",
        {
            "code": "MAG-1",
            "metal_lot_id": lot_id,
            "run_on": "2026-03-03",
            "operator": "Jo",
            "input_kg": 10000,
            "ferrous_kg": 5700,
            "nonferrous_kg": 3800,
            "reject_kg": 300,
            "magnet_strength_mt": 120,
        },
    )
    assert magnet["status"] == "recorded"
    verified = transition_record(
        store, registry, "magnet-separation-run", row_int(magnet, "id"), "verified"
    )
    assert verified["status"] == "verified"
    eddy = create_record(
        store,
        registry,
        "eddy-current-run",
        {
            "code": "EDDY-1",
            "metal_lot_id": lot_id,
            "run_on": "2026-03-03",
            "operator": "Jo",
            "input_kg": 3800,
            "recovered_kg": 3200,
            "residue_kg": 400,
            "reject_kg": 100,
            "rotor_hz": 50,
        },
    )
    assert row_int(eddy, "recovered_kg") == 3200
    grade = create_record(
        store,
        registry,
        "metal-grade",
        {
            "code": "GR-CU-WIRE",
            "facility_id": facility_id,
            "label": "Copper wire",
            "metal_type": "copper",
            "grade": "wire",
            "max_contamination_bp": 200,
            "max_moisture_bp": 500,
        },
    )
    assert grade["status"] == "draft"
    assert row_int(grade, "price_cents_per_kg") == 0
    shear = create_record(
        store,
        registry,
        "shear-order",
        {
            "code": "SH-1",
            "facility_id": facility_id,
            "metal_lot_id": lot_id,
            "metal_grade_id": row_int(grade, "id"),
            "label": "Shear beams",
            "ordered_on": "2026-03-04",
            "due_on": "2026-03-06",
            "input_kg": 10000,
            "target_length_mm": 1500,
        },
    )
    assert shear["status"] == "planned"
    updated = update_record(store, registry, "shear-order", row_int(shear, "id"), {"output_kg": 10})
    assert row_int(updated, "output_kg") == 10


def test_bale_target_and_validation(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    bale = create_record(
        store,
        registry,
        "metal-bale",
        {
            "code": "MB-1",
            "facility_id": facility_id,
            "label": "Copper bale",
            "metal_type": "copper",
            "baled_on": "2026-03-05",
            "kg": 800,
            "length_mm": 1200,
            "width_mm": 800,
            "height_mm": 800,
            "density_kg_per_m3": 1042,
            "price_cents_per_kg": 775,
            "total_cents": 620000,
        },
    )
    assert bale["status"] == "stored"
    assert bale["metal_lot_id"] is None
    for target in ("reserved", "shipped"):
        moved = transition_record(store, registry, "metal-bale", row_int(bale, "id"), target)
        assert moved["status"] == target
    target_row = create_record(
        store,
        registry,
        "metal-target",
        {
            "code": "MT-2026-03",
            "facility_id": facility_id,
            "label": "March steel",
            "metal_type": "steel",
            "period_start": "2026-03-01",
            "period_end": "2026-03-31",
            "target_kg": 100000,
            "target_recovery_bp": 8500,
        },
    )
    assert target_row["status"] == "open"
    assert row_int(target_row, "actual_kg") == 0
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "metal-lot",
            {
                "code": "LOT-BAD",
                "facility_id": facility_id,
                "metal_source_id": 999,
                "label": "Missing source",
                "received_on": "2026-03-02",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "metal-bale",
            {
                "code": "MB-BAD",
                "facility_id": facility_id,
                "label": "Bad type",
                "metal_type": "titanium",
                "baled_on": "2026-03-05",
            },
        )
