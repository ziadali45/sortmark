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
    assert versions[-3:] == [69, 70, 71]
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
