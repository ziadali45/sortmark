"""Organics entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_organics import ORGANICS_SPECS
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_organics import ORGANICS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "organics.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_party(store: Store, registry: SpecRegistry) -> int:
    party = create_record(
        store, registry, "party", {"code": "FARM1", "name": "Hill Farm", "kind": "buyer"}
    )
    return row_int(party, "id")


def seed_batch(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "FB-1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "feedstock-batch",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Canteen food waste",
            "kind": "food_waste",
            "received_on": "2026-03-02",
            "wet_kg": 12000,
            "moisture_bp": 7200,
            "carbon_bp": 4200,
            "nitrogen_bp": 210,
            "contamination_bp": 120,
        },
    )


def seed_windrow(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "W-1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "windrow",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Pad A row 1",
            "formed_on": "2026-03-03",
            "initial_kg": 40000,
            "current_kg": 40000,
            "length_m": 60,
        },
    )


def test_organics_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in ORGANICS_SPECS] == [
        "feedstock-batch",
        "windrow",
        "windrow-turning",
        "compost-screening",
        "compost-quality-test",
        "digestate-tank",
        "biogas-reading",
        "compost-dispatch",
    ]
    for spec in ORGANICS_SPECS:
        assert registry.get(spec.name).table == spec.table
    assert [version for version, _ in ORGANICS_MIGRATIONS] == [69, 70, 71]
    versions = [version for version, _ in all_migrations()]
    assert versions[-15:] == [69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83]
    assert versions == sorted(set(versions))


def test_feedstock_batch_defaults_and_transition(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    batch = seed_batch(store, registry, facility_id)
    assert batch["status"] == "received"
    assert batch["party_id"] is None
    assert row_int(batch, "wet_kg") == 12000
    accepted = transition_record(
        store, registry, "feedstock-batch", row_int(batch, "id"), "accepted"
    )
    assert accepted["status"] == "accepted"
    consumed = transition_record(
        store, registry, "feedstock-batch", row_int(batch, "id"), "consumed"
    )
    assert consumed["status"] == "consumed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "feedstock-batch", row_int(batch, "id"), "accepted")


def test_windrow_lifecycle_and_lookup(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow = seed_windrow(store, registry, facility_id)
    assert windrow["status"] == "forming"
    found = get_by_code(store, registry, "windrow", "W-1")
    assert row_int(found, "current_kg") == 40000
    updated = update_record(
        store, registry, "windrow", row_int(windrow, "id"), {"current_kg": 38500}
    )
    assert row_int(updated, "current_kg") == 38500
    for target in ("active", "curing", "mature", "screened", "closed"):
        moved = transition_record(store, registry, "windrow", row_int(windrow, "id"), target)
        assert moved["status"] == target
    assert [row["code"] for row in list_records(store, registry, "windrow")] == ["W-1"]
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "windrow",
            {
                "code": "W-2",
                "facility_id": facility_id,
                "label": "Bad row",
                "formed_on": "2026-03-04",
                "initial_kg": -5,
            },
        )


def test_turning_screening_and_quality_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    turning = create_record(
        store,
        registry,
        "windrow-turning",
        {
            "code": "T-1",
            "windrow_id": windrow_id,
            "turned_on": "2026-03-06",
            "operator": "Jo",
            "temp_before_c_x10": 620,
            "temp_after_c_x10": 540,
            "moisture_bp": 5600,
            "water_added_litres": 800,
        },
    )
    assert turning["status"] == "recorded"
    verified = transition_record(
        store, registry, "windrow-turning", row_int(turning, "id"), "verified"
    )
    assert verified["status"] == "verified"
    screening = create_record(
        store,
        registry,
        "compost-screening",
        {
            "code": "S-1",
            "windrow_id": windrow_id,
            "screened_on": "2026-05-01",
            "operator": "Jo",
            "input_kg": 20000,
            "fine_kg": 13000,
            "oversize_kg": 5000,
            "reject_kg": 1200,
        },
    )
    assert row_int(screening, "screen_mm") == 10
    quality = create_record(
        store,
        registry,
        "compost-quality-test",
        {
            "code": "Q-1",
            "windrow_id": windrow_id,
            "tested_on": "2026-04-28",
            "tester": "Lab",
            "moisture_bp": 4000,
            "organic_matter_bp": 3500,
            "germination_bp": 8500,
            "stability_index": 8,
        },
    )
    assert quality["pathogen_result"] == "pending"
    assert row_int(quality, "germination_bp") == 8500


def test_digestate_biogas_and_dispatch_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    party_id = seed_party(store, registry)
    tank = create_record(
        store,
        registry,
        "digestate-tank",
        {
            "code": "DT-1",
            "facility_id": facility_id,
            "label": "Digestate store",
            "capacity_litres": 50000,
            "current_litres": 38000,
            "solids_bp": 450,
            "emptied_on": "2026-02-15",
        },
    )
    assert tank["status"] == "in_service"
    reading = create_record(
        store,
        registry,
        "biogas-reading",
        {
            "code": "BG-1",
            "facility_id": facility_id,
            "digestate_tank_id": row_int(tank, "id"),
            "read_on": "2026-03-06",
            "reader": "Jo",
            "methane_bp": 5800,
            "co2_bp": 3900,
            "flow_m3": 1200,
            "pressure_mbar": 12,
        },
    )
    assert row_int(reading, "methane_bp") == 5800
    dispatch = create_record(
        store,
        registry,
        "compost-dispatch",
        {
            "code": "CD-1",
            "facility_id": facility_id,
            "party_id": party_id,
            "dispatched_on": "2026-05-03",
            "kg": 12500,
            "grade": "premium",
            "price_cents_per_tonne": 2400,
            "total_cents": 37500,
        },
    )
    assert dispatch["status"] == "planned"
    assert dispatch["windrow_id"] is None
    for target in ("loaded", "dispatched", "delivered"):
        moved = transition_record(
            store, registry, "compost-dispatch", row_int(dispatch, "id"), target
        )
        assert moved["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "compost-dispatch", row_int(dispatch, "id"), "cancelled")
