"""Water arithmetic rules and gated operations, exact values."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import build_registry, open_store
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.water import (
    clean_tank,
    close_water_target,
    days_of_supply,
    dust_rate_litres_per_minute,
    leak_priority,
    quality_verdict,
    record_dust_run,
    record_quality_test,
    record_tank_reading,
    record_washdown,
    refill_tank,
    repair_leak,
    source_headroom_bp,
    tank_clean_due,
    tank_fill_bp,
    tank_standing,
    target_progress_bp,
    water_cost_cents,
)
from sortmark.water_reports import water_report


def test_tank_fill_and_standing_bands() -> None:
    assert tank_fill_bp(20000, 12000) == 6000
    assert tank_fill_bp(20000, 0) == 0
    assert tank_fill_bp(20000, 20000) == 10000
    assert tank_fill_bp(3, 1) == 3333
    assert tank_standing(20000, 0, 2000) == "empty"
    assert tank_standing(20000, 2000, 2000) == "low"
    assert tank_standing(20000, 2001, 2000) == "ok"
    assert tank_standing(20000, 18999, 2000) == "ok"
    assert tank_standing(20000, 19000, 2000) == "full"
    with pytest.raises(ValidationError):
        tank_fill_bp(20000, 20001)
    with pytest.raises(ValidationError):
        tank_fill_bp(0, 0)


def test_supply_headroom_and_cost_arithmetic() -> None:
    assert days_of_supply(12000, 3000) == 4
    assert days_of_supply(11999, 3000) == 3
    assert days_of_supply(0, 3000) == 0
    assert source_headroom_bp(50000, 12500) == 7500
    assert source_headroom_bp(50000, 50000) == 0
    assert water_cost_cents(50000, 120) == 6000
    assert water_cost_cents(1500, 120) == 180
    assert water_cost_cents(4, 120) == 0
    assert water_cost_cents(5, 100) == 1
    assert dust_rate_litres_per_minute(3000, 45) == 66
    assert dust_rate_litres_per_minute(3000, 40) == 75
    with pytest.raises(ValidationError):
        source_headroom_bp(50000, 50001)
    with pytest.raises(ValidationError):
        days_of_supply(100, 0)


def test_quality_verdict_bands() -> None:
    assert quality_verdict(70, 10, 500) == "pass"
    assert quality_verdict(60, 10, 500) == "marginal"
    assert quality_verdict(63, 10, 500) == "marginal"
    assert quality_verdict(64, 10, 500) == "pass"
    assert quality_verdict(59, 10, 500) == "fail"
    assert quality_verdict(91, 10, 500) == "fail"
    assert quality_verdict(70, 45, 500) == "marginal"
    assert quality_verdict(70, 44, 500) == "pass"
    assert quality_verdict(70, 51, 500) == "fail"
    assert quality_verdict(70, 10, 2250) == "marginal"
    assert quality_verdict(70, 10, 2249) == "pass"
    assert quality_verdict(70, 10, 2501) == "fail"


def test_leak_priority_target_and_cleaning() -> None:
    assert leak_priority("minor", 500, 10) == 50
    assert leak_priority("major", 500, 10) == 150
    assert leak_priority("burst", 500, 10) == 450
    assert leak_priority("minor", 500, 0) == 5
    assert target_progress_bp(100000, 75000) == 7500
    assert target_progress_bp(100000, 110000) == 11000
    assert tank_clean_due("2026-01-05", "2026-01-06") == "ok"
    assert tank_clean_due("2026-01-05", "2026-06-25") == "due_soon"
    assert tank_clean_due("2026-01-05", "2026-07-04") == "due_soon"
    assert tank_clean_due("2026-01-05", "2026-07-05") == "overdue"
    with pytest.raises(ValidationError):
        leak_priority("catastrophic", 500, 10)


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = open_store(tmp_path / "plant.db")
    yield opened
    opened.close()


def seed_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, borehole source and a 20k tank holding 12k."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    facility_id = row_int(facility, "id")
    source = create_record(
        store,
        registry,
        "water-source",
        {
            "code": "SRC-1",
            "facility_id": facility_id,
            "label": "Borehole",
            "kind": "borehole",
            "daily_limit_litres": 50000,
            "cost_cents_per_kilolitre": 120,
        },
    )
    tank = create_record(
        store,
        registry,
        "water-tank",
        {
            "code": "TNK-1",
            "facility_id": facility_id,
            "source_id": row_int(source, "id"),
            "label": "Dust tank",
            "capacity_litres": 20000,
            "current_litres": 12000,
            "low_level_litres": 2000,
            "cleaned_on": "2026-01-05",
        },
    )
    return {
        "facility_id": facility_id,
        "source_id": row_int(source, "id"),
        "tank_id": row_int(tank, "id"),
    }


def test_tank_reading_restates_level(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    result = record_tank_reading(
        store,
        registry,
        ids["tank_id"],
        code="RDG-1",
        read_on="2026-02-01",
        reader="Sam",
        level_litres=15000,
    )
    assert result["fill_bp"] == 7500
    assert result["standing"] == "ok"
    tank = get_record(store, registry, "water-tank", ids["tank_id"])
    assert tank["current_litres"] == 15000
    with pytest.raises(ValidationError):
        record_tank_reading(
            store,
            registry,
            ids["tank_id"],
            code="RDG-2",
            read_on="2026-02-02",
            reader="Sam",
            level_litres=20001,
        )
    tank = get_record(store, registry, "water-tank", ids["tank_id"])
    assert tank["current_litres"] == 15000


def test_dust_run_and_washdown_draw_tank(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    run = record_dust_run(
        store,
        registry,
        code="DST-1",
        facility_id=ids["facility_id"],
        area="stockyard",
        run_on="2026-02-01",
        operator="Sam",
        duration_minutes=40,
        litres_used=3000,
        tank_id=ids["tank_id"],
    )
    assert run["rate_litres_per_minute"] == 75
    tank = get_record(store, registry, "water-tank", ids["tank_id"])
    assert tank["current_litres"] == 9000
    wash = record_washdown(
        store,
        registry,
        code="WSH-1",
        facility_id=ids["facility_id"],
        area="bays",
        washed_on="2026-02-01",
        operator="Sam",
        litres_used=1500,
        detergent_ml=250,
        tank_id=ids["tank_id"],
    )
    assert wash["event"]["detergent_ml"] == 250
    tank = get_record(store, registry, "water-tank", ids["tank_id"])
    assert tank["current_litres"] == 7500
    with pytest.raises(ConflictError):
        record_dust_run(
            store,
            registry,
            code="DST-2",
            facility_id=ids["facility_id"],
            area="stockyard",
            run_on="2026-02-02",
            operator="Sam",
            duration_minutes=40,
            litres_used=8000,
            tank_id=ids["tank_id"],
        )
    tank = get_record(store, registry, "water-tank", ids["tank_id"])
    assert tank["current_litres"] == 7500


def test_quality_failure_restricts_source(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    failed = record_quality_test(
        store,
        registry,
        code="QT-1",
        facility_id=ids["facility_id"],
        tested_on="2026-02-01",
        tester="Lab",
        ph_x10=55,
        turbidity_ntu_x10=10,
        conductivity_us_cm=500,
        source_id=ids["source_id"],
    )
    assert failed["verdict"] == "fail"
    assert failed["source_status"] == "restricted"
    passed = record_quality_test(
        store,
        registry,
        code="QT-2",
        facility_id=ids["facility_id"],
        tested_on="2026-02-03",
        tester="Lab",
        ph_x10=70,
        turbidity_ntu_x10=10,
        conductivity_us_cm=500,
        source_id=ids["source_id"],
    )
    assert passed["verdict"] == "pass"
    assert passed["source_status"] == "active"


def test_refill_and_clean_tank(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    refilled = refill_tank(store, registry, ids["tank_id"], litres=5000)
    assert refilled["fill_bp"] == 8500
    with pytest.raises(ConflictError):
        refill_tank(store, registry, ids["tank_id"], litres=3001)
    cleaned = clean_tank(store, registry, ids["tank_id"], cleaned_on="2026-02-10")
    assert cleaned["status"] == "in_service"
    assert cleaned["current_litres"] == 0
    assert cleaned["cleaned_on"] == "2026-02-10"
    with pytest.raises(ValidationError):
        clean_tank(store, registry, ids["tank_id"], cleaned_on="2026-02-09")


def test_repair_leak_and_close_target(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    leak = create_record(
        store,
        registry,
        "leak-report",
        {
            "code": "LEAK-1",
            "facility_id": ids["facility_id"],
            "tank_id": ids["tank_id"],
            "location": "tank outlet",
            "reported_on": "2026-02-01",
            "severity": "major",
            "loss_litres_per_day": 500,
        },
    )
    repaired = repair_leak(store, registry, row_int(leak, "id"), repaired_on="2026-02-11")
    assert repaired["days_open"] == 10
    assert repaired["litres_lost"] == 5000
    assert repaired["priority"] == 150
    target = create_record(
        store,
        registry,
        "water-target",
        {
            "code": "TGT-1",
            "facility_id": ids["facility_id"],
            "period_start": "2026-02-01",
            "period_days": 28,
            "target_litres": 100000,
        },
    )
    closed = close_water_target(store, registry, row_int(target, "id"), actual_litres=90000)
    assert closed["outcome"] == "met"
    assert closed["progress_bp"] == 9000
    target2 = create_record(
        store,
        registry,
        "water-target",
        {
            "code": "TGT-2",
            "facility_id": ids["facility_id"],
            "period_start": "2026-03-01",
            "target_litres": 100000,
        },
    )
    missed = close_water_target(store, registry, row_int(target2, "id"), actual_litres=100001)
    assert missed["outcome"] == "missed"
    assert missed["progress_bp"] == 10000


def test_water_report_aggregates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    record_dust_run(
        store,
        registry,
        code="DST-1",
        facility_id=ids["facility_id"],
        area="stockyard",
        run_on="2026-02-01",
        operator="Sam",
        duration_minutes=40,
        litres_used=3000,
        tank_id=ids["tank_id"],
    )
    record_washdown(
        store,
        registry,
        code="WSH-1",
        facility_id=ids["facility_id"],
        area="stockyard",
        washed_on="2026-02-01",
        operator="Sam",
        litres_used=1500,
        tank_id=ids["tank_id"],
    )
    create_record(
        store,
        registry,
        "leak-report",
        {
            "code": "LEAK-1",
            "facility_id": ids["facility_id"],
            "location": "haul road main",
            "reported_on": "2026-02-01",
            "severity": "burst",
            "loss_litres_per_day": 2000,
        },
    )
    report = water_report(store, registry, on_date="2026-02-11")
    assert report["stored_litres"] == 7500
    assert report["low_tanks"] == 0
    assert report["leak_loss_litres_per_day"] == 2000
    use = report["use_by_area"]
    assert use[0]["area"] == "stockyard"
    assert use[0]["total_litres"] == 4500
    assert use[0]["events"] == 2
    leaks = report["open_leaks"]
    assert leaks[0]["days_open"] == 10
    assert leaks[0]["litres_lost"] == 20000
    assert leaks[0]["priority"] == 1800
    assert report["quality"] == {"tests": 0, "pass": 0, "marginal": 0, "fail": 0}
