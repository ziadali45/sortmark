"""Organics SQL reports: exact aggregates over a seeded pad."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.organics_reports import (
    biogas_summary,
    digestate_standings,
    dispatch_by_grade,
    feedstock_by_kind,
    organics_report,
    quality_summary,
    screening_summary,
    turning_compliance,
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


def seed_turning(
    store: Store, registry: SpecRegistry, windrow_id: int, code: str, temp: int, water: int
) -> None:
    create_record(
        store,
        registry,
        "windrow-turning",
        {
            "code": code,
            "windrow_id": windrow_id,
            "turned_on": "2026-03-06",
            "operator": "Jo",
            "temp_before_c_x10": temp,
            "temp_after_c_x10": temp - 80,
            "moisture_bp": 5600,
            "water_added_litres": water,
        },
    )


def test_turning_compliance_exact(store: Store, registry: SpecRegistry) -> None:
    _, _, windrow_id = seed_pad(store, registry)
    assert turning_compliance(store)["turnings"] == 0
    seed_turning(store, registry, windrow_id, "T-1", 620, 800)
    seed_turning(store, registry, windrow_id, "T-2", 760, 0)
    seed_turning(store, registry, windrow_id, "T-3", 500, 400)
    assert turning_compliance(store) == {
        "turnings": 3,
        "sanitising": 1,
        "overheating": 1,
        "water_added_litres": 1200,
        "compliance_bp": 3333,
    }


def test_screening_and_quality_summaries(store: Store, registry: SpecRegistry) -> None:
    _, _, windrow_id = seed_pad(store, registry)
    assert screening_summary(store)["screenings"] == 0
    create_record(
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
    assert screening_summary(store) == {
        "screenings": 1,
        "input_kg": 20000,
        "fine_kg": 13000,
        "oversize_kg": 5000,
        "reject_kg": 1200,
        "loss_kg": 800,
        "fine_yield_bp": 6500,
    }
    for code, germination, result in (("Q-1", 8500, "pass"), ("Q-2", 6500, "fail")):
        create_record(
            store,
            registry,
            "compost-quality-test",
            {
                "code": code,
                "windrow_id": windrow_id,
                "tested_on": "2026-04-28",
                "tester": "Lab",
                "moisture_bp": 4000,
                "organic_matter_bp": 3500,
                "germination_bp": germination,
                "stability_index": 8,
                "pathogen_result": result,
            },
        )
    assert quality_summary(store) == {
        "tests": 2,
        "by_pathogen_result": {"fail": 1, "pass": 1},
        "mean_germination_bp": 7500,
    }


def test_digestate_standings_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, _ = seed_pad(store, registry)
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
    assert digestate_standings(store) == [
        {
            "tank_id": row_int(tank, "id"),
            "code": "DT-1",
            "label": "Digestate store",
            "facility_id": facility_id,
            "status": "in_service",
            "capacity_litres": 50000,
            "current_litres": 38000,
            "headroom_litres": 12000,
            "fill_bp": 7600,
            "standing": "ok",
            "solids_bp": 450,
        }
    ]


def seed_biogas_and_dispatch(
    store: Store, registry: SpecRegistry, facility_id: int, party_id: int
) -> None:
    for code, methane, co2, flow in (("BG-1", 5800, 3900, 1200), ("BG-2", 3200, 6100, 800)):
        create_record(
            store,
            registry,
            "biogas-reading",
            {
                "code": code,
                "facility_id": facility_id,
                "read_on": "2026-03-06",
                "reader": "Jo",
                "methane_bp": methane,
                "co2_bp": co2,
                "flow_m3": flow,
                "pressure_mbar": 12,
            },
        )
    for code, grade, kg, total, cancel in (
        ("CD-1", "premium", 12500, 37500, False),
        ("CD-2", "standard", 10000, 24000, False),
        ("CD-3", "premium", 5000, 15000, True),
    ):
        dispatch = create_record(
            store,
            registry,
            "compost-dispatch",
            {
                "code": code,
                "facility_id": facility_id,
                "party_id": party_id,
                "dispatched_on": "2026-05-03",
                "kg": kg,
                "grade": grade,
                "price_cents_per_tonne": 2400,
                "total_cents": total,
            },
        )
        if cancel:
            transition_record(
                store, registry, "compost-dispatch", row_int(dispatch, "id"), "cancelled"
            )


def test_biogas_and_dispatch_summaries(store: Store, registry: SpecRegistry) -> None:
    facility_id, party_id, _ = seed_pad(store, registry)
    assert biogas_summary(store)["readings"] == 0
    seed_biogas_and_dispatch(store, registry, facility_id, party_id)
    assert biogas_summary(store) == {
        "readings": 2,
        "flow_m3": 2000,
        "methane_m3": 952,
        "mean_methane_bp": 4760,
        "energy_kwh": 9520,
        "flare_readings": 1,
    }
    assert dispatch_by_grade(store) == [
        {
            "grade": "premium",
            "dispatches": 1,
            "kg": 12500,
            "total_cents": 37500,
            "mean_cents_per_tonne": 3000,
        },
        {
            "grade": "standard",
            "dispatches": 1,
            "kg": 10000,
            "total_cents": 24000,
            "mean_cents_per_tonne": 2400,
        },
    ]


def test_combined_organics_report(store: Store, registry: SpecRegistry) -> None:
    facility_id, party_id, windrow_id = seed_pad(store, registry)
    seed_batch(store, registry, facility_id, "FB-1", "food_waste", 12000, 7200, accept=True)
    seed_turning(store, registry, windrow_id, "T-1", 620, 800)
    seed_biogas_and_dispatch(store, registry, facility_id, party_id)
    report = organics_report(store, registry, on_date="2026-03-31")
    assert report["on_date"] == "2026-03-31"
    assert report["live_windrows"] == 1
    assert report["windrow_kg"] == 26000
    assert report["digestate_litres"] == 0
    turning = report["turning"]
    assert isinstance(turning, dict)
    assert turning["compliance_bp"] == 10000
    biogas = report["biogas"]
    assert isinstance(biogas, dict)
    assert biogas["energy_kwh"] == 9520
