"""Organics SQL reports: exact aggregates over a seeded pad."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.organics_reports import (
    feedstock_by_kind,
    windrow_standings,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "organics-reports.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_pad(store: Store, registry: SpecRegistry) -> tuple[int, int, int]:
    """Seed one facility, party and windrow; return their ids."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    facility_id = row_int(facility, "id")
    party = create_record(
        store, registry, "party", {"code": "FARM1", "name": "Hill Farm", "kind": "buyer"}
    )
    windrow = create_record(
        store,
        registry,
        "windrow",
        {
            "code": "W-1",
            "facility_id": facility_id,
            "label": "Pad A row 1",
            "formed_on": "2026-03-03",
            "initial_kg": 40000,
            "current_kg": 26000,
            "length_m": 60,
        },
    )
    windrow_id = row_int(windrow, "id")
    transition_record(store, registry, "windrow", windrow_id, "active")
    return facility_id, row_int(party, "id"), windrow_id


def seed_batch(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    code: str,
    kind: str,
    wet_kg: int,
    moisture_bp: int,
    *,
    accept: bool = False,
) -> None:
    batch = create_record(
        store,
        registry,
        "feedstock-batch",
        {
            "code": code,
            "facility_id": facility_id,
            "label": f"Batch {code}",
            "kind": kind,
            "received_on": "2026-03-02",
            "wet_kg": wet_kg,
            "moisture_bp": moisture_bp,
            "carbon_bp": 4200,
            "nitrogen_bp": 210,
            "contamination_bp": 120,
        },
    )
    if accept:
        transition_record(store, registry, "feedstock-batch", row_int(batch, "id"), "accepted")


def test_feedstock_by_kind_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, _ = seed_pad(store, registry)
    seed_batch(store, registry, facility_id, "FB-1", "food_waste", 12000, 7200, accept=True)
    seed_batch(store, registry, facility_id, "FB-2", "green_waste", 8000, 3200)
    seed_batch(store, registry, facility_id, "FB-3", "food_waste", 6000, 6600, accept=True)
    assert feedstock_by_kind(store) == [
        {
            "kind": "food_waste",
            "status": "accepted",
            "batches": 2,
            "wet_kg": 18000,
            "mean_moisture_bp": 7000,
        },
        {
            "kind": "green_waste",
            "status": "received",
            "batches": 1,
            "wet_kg": 8000,
            "mean_moisture_bp": 3200,
        },
    ]


def test_windrow_standings_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, windrow_id = seed_pad(store, registry)
    closed = create_record(
        store,
        registry,
        "windrow",
        {
            "code": "W-0",
            "facility_id": facility_id,
            "label": "Old row",
            "formed_on": "2026-01-05",
            "initial_kg": 30000,
            "current_kg": 0,
        },
    )
    for target in ("active", "curing", "mature", "screened", "closed"):
        transition_record(store, registry, "windrow", row_int(closed, "id"), target)
    rows = windrow_standings(store, registry, on_date="2026-03-31")
    assert rows == [
        {
            "windrow_id": windrow_id,
            "code": "W-1",
            "label": "Pad A row 1",
            "facility_id": facility_id,
            "status": "active",
            "age_days": 28,
            "expected_phase": "curing",
            "initial_kg": 40000,
            "current_kg": 26000,
            "mass_loss_bp": 3500,
        }
    ]
    update_record(store, registry, "windrow", windrow_id, {"current_kg": 20000})
    assert windrow_standings(store, registry, on_date="2026-03-31")[0]["mass_loss_bp"] == 5000
