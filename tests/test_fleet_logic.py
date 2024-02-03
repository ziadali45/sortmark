"""Fleet fuel balance, consumption, inspections, services, reports."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.cli_fleet import FLEET_COMMAND_PERMISSIONS, add_fleet_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.fleet import (
    complete_fleet_service,
    complete_vehicle_inspection,
    consumption_ml_per_100km,
    days_of_cover,
    fuel_value_cents,
    inspection_outcome,
    issue_fuel,
    last_odometer_km,
    licence_status,
    next_service_due,
    receive_fuel_delivery,
    record_odometer,
    sweep_driver_checks,
    tank_level_bp,
    tank_ullage_litres,
    tyre_life_bp,
)
from sortmark.fleet_reports import (
    delivery_summary,
    fuel_consumption,
    inspection_summary,
    licence_expiry,
    services_due,
    tank_levels,
    tyre_alerts,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_fleet_specs import fleet_registry, fleet_store, seed_base, seed_tank


@pytest.fixture()
def registry() -> SpecRegistry:
    return fleet_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = fleet_store(tmp_path / "fleet.db")
    yield opened
    opened.close()


def test_consumption_exact_values() -> None:
    # 120 litres over 800 km is 15.0 litres per 100 km.
    assert consumption_ml_per_100km(120, 800) == 15000
    assert consumption_ml_per_100km(0, 800) == 0
    # 37 litres over 260 km: 14230.76 ml rounds half-up to 14231.
    assert consumption_ml_per_100km(37, 260) == 14231
    with pytest.raises(ValidationError):
        consumption_ml_per_100km(10, 0)
    with pytest.raises(ValidationError):
        consumption_ml_per_100km(-1, 100)


def test_tank_ullage_level_and_cover() -> None:
    assert tank_ullage_litres(5000, 2000) == 3000
    assert tank_ullage_litres(5000, 5000) == 0
    assert tank_level_bp(5000, 2000) == 4000
    assert tank_level_bp(3000, 1000) == 3333
    assert days_of_cover(2000, 300) == 6
    assert days_of_cover(2000, 2000) == 1
    assert days_of_cover(0, 300) == 0
    with pytest.raises(ValidationError):
        tank_ullage_litres(5000, 5001)
    with pytest.raises(ValidationError):
        days_of_cover(100, 0)


def test_fuel_value_and_tyre_life() -> None:
    assert fuel_value_cents(120, 145) == 17400
    assert fuel_value_cents(2000, 150) == 300000
    # New 8.0mm, legal 1.6mm: at 4.5mm usable 2.9 of 6.4 = 4531 bp.
    assert tyre_life_bp(45, 80) == 4531
    assert tyre_life_bp(80, 80) == 10000
    assert tyre_life_bp(16, 80) == 0
    assert tyre_life_bp(10, 80) == 0
    with pytest.raises(ValidationError):
        tyre_life_bp(45, 16)


def test_licence_status_boundaries() -> None:
    assert licence_status("2028-03-31", "2027-01-05") == "valid"
    assert licence_status("2027-02-04", "2027-01-05") == "expiring"
    assert licence_status("2027-01-05", "2027-01-05") == "expiring"
    assert licence_status("2027-01-04", "2027-01-05") == "expired"
    assert licence_status("2027-02-05", "2027-01-05") == "valid"


def test_next_service_due_and_inspection_outcome() -> None:
    due = next_service_due(
        completed_on="2027-01-15", odometer_km=84500, interval_days=180, interval_km=20000
    )
    assert due.due_on == "2027-07-14"
    assert due.due_odometer_km == 104500
    assert inspection_outcome(25, 25, 0) == (10000, "completed")
    assert inspection_outcome(20, 25, 0) == (8000, "completed")
    assert inspection_outcome(19, 25, 0) == (7600, "failed")
    assert inspection_outcome(25, 25, 1) == (10000, "failed")
    with pytest.raises(ValidationError):
        inspection_outcome(26, 25, 0)
    with pytest.raises(ValidationError):
        next_service_due(completed_on="2027-01-15", odometer_km=1, interval_days=0, interval_km=5)


def seed_delivery(
    store: Store, registry: SpecRegistry, ids: dict[str, int], tank_id: int, litres: int = 2000
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "fuel-delivery",
        {
            "code": "DEL-1",
            "tank_id": tank_id,
            "party_id": ids["party_id"],
            "delivered_on": "2027-01-08",
            "litres": litres,
            "unit_cost_cents": 150,
        },
    )


def test_receive_fuel_delivery_fills_tank(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    delivery = seed_delivery(store, registry, ids, row_int(tank, "id"))
    received = receive_fuel_delivery(store, registry, row_int(delivery, "id"))
    assert received["status"] == "received"
    assert received["total_cents"] == 300000
    after = get_record(store, registry, "fuel-tank", row_int(tank, "id"))
    assert after["level_litres"] == 4000
    assert after["last_cost_cents_per_litre"] == 150
    with pytest.raises(ConflictError, match="not scheduled"):
        receive_fuel_delivery(store, registry, row_int(delivery, "id"))


def test_receive_delivery_over_ullage_refused(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    # Ullage is 3000 litres; a 3001-litre delivery cannot land.
    delivery = seed_delivery(store, registry, ids, row_int(tank, "id"), litres=3001)
    with pytest.raises(ConflictError, match="exceeds ullage 3000"):
        receive_fuel_delivery(store, registry, row_int(delivery, "id"))
    after = get_record(store, registry, "fuel-tank", row_int(tank, "id"))
    assert after["level_litres"] == 2000
    unchanged = get_record(store, registry, "fuel-delivery", row_int(delivery, "id"))
    assert unchanged["status"] == "scheduled"
    assert unchanged["total_cents"] == 0


def test_issue_fuel_draws_down_and_prices(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    issue = issue_fuel(
        store,
        registry,
        row_int(tank, "id"),
        code="ISSUE-1",
        vehicle_id=ids["vehicle_id"],
        issued_on="2027-01-10",
        litres=120,
        odometer_km=84500,
        driver_name="A. Driver",
    )
    assert issue["status"] == "recorded"
    assert issue["cost_cents"] == 17400
    after = get_record(store, registry, "fuel-tank", row_int(tank, "id"))
    assert after["level_litres"] == 1880
    assert last_odometer_km(store, registry, ids["vehicle_id"]) == 84500


def test_issue_fuel_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    issue_fuel(
        store,
        registry,
        row_int(tank, "id"),
        code="ISSUE-1",
        vehicle_id=ids["vehicle_id"],
        issued_on="2027-01-10",
        litres=120,
        odometer_km=84500,
        driver_name="A. Driver",
    )
    with pytest.raises(ConflictError, match="cannot issue 2000"):
        issue_fuel(
            store,
            registry,
            row_int(tank, "id"),
            code="ISSUE-2",
            vehicle_id=ids["vehicle_id"],
            issued_on="2027-01-11",
            litres=2000,
            odometer_km=84600,
            driver_name="A. Driver",
        )
    with pytest.raises(ValidationError, match="below last recorded 84500"):
        issue_fuel(
            store,
            registry,
            row_int(tank, "id"),
            code="ISSUE-2",
            vehicle_id=ids["vehicle_id"],
            issued_on="2027-01-11",
            litres=50,
            odometer_km=84000,
            driver_name="A. Driver",
        )
    assert len(list_records(store, registry, "fuel-issue")) == 1
    after = get_record(store, registry, "fuel-tank", row_int(tank, "id"))
    assert after["level_litres"] == 1880


def test_record_odometer_distance_and_monotonic(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    first = record_odometer(
        store,
        registry,
        ids["vehicle_id"],
        code="ODO-1",
        read_on="2027-01-10",
        odometer_km=84500,
    )
    assert first["distance_km"] == 84500
    second = record_odometer(
        store,
        registry,
        ids["vehicle_id"],
        code="ODO-2",
        read_on="2027-01-17",
        odometer_km=85300,
        source="inspection",
    )
    assert second["distance_km"] == 800
    with pytest.raises(ValidationError, match="below last recorded 85300"):
        record_odometer(
            store,
            registry,
            ids["vehicle_id"],
            code="ODO-3",
            read_on="2027-01-18",
            odometer_km=85000,
        )
    assert len(list_records(store, registry, "odometer-reading")) == 2


def seed_inspection(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "VINSP-1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "vehicle-inspection",
        {
            "code": code,
            "vehicle_id": ids["vehicle_id"],
            "facility_id": ids["facility_id"],
            "inspected_on": "2027-01-10",
            "inspector": "M. Fitter",
            "checks_total": 25,
        },
    )


def test_complete_vehicle_inspection_outcomes(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    passed = seed_inspection(store, registry, ids)
    done = complete_vehicle_inspection(store, registry, row_int(passed, "id"), checks_passed=23)
    assert done["status"] == "completed"
    assert done["score_bp"] == 9200
    failed = seed_inspection(store, registry, ids, code="VINSP-2")
    outcome = complete_vehicle_inspection(
        store, registry, row_int(failed, "id"), checks_passed=25, defects=2
    )
    assert outcome["status"] == "failed"
    assert outcome["score_bp"] == 10000
    assert outcome["defects"] == 2
    with pytest.raises(ConflictError, match="not planned"):
        complete_vehicle_inspection(store, registry, row_int(passed, "id"), checks_passed=25)


def test_complete_fleet_service_books_next(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    service = create_record(
        store,
        registry,
        "fleet-service",
        {
            "code": "SVC-1",
            "vehicle_id": ids["vehicle_id"],
            "kind": "major",
            "due_on": "2027-01-15",
            "due_odometer_km": 85000,
        },
    )
    result = complete_fleet_service(
        store,
        registry,
        row_int(service, "id"),
        completed_on="2027-01-15",
        odometer_km=84500,
        cost_cents=95000,
        next_code="SVC-2",
    )
    completed = result["service"]
    assert isinstance(completed, dict)
    assert completed["status"] == "completed"
    assert completed["cost_cents"] == 95000
    following = result["next_service"]
    assert isinstance(following, dict)
    assert following["code"] == "SVC-2"
    assert following["status"] == "scheduled"
    assert following["due_on"] == "2027-07-14"
    assert following["due_odometer_km"] == 104500
    with pytest.raises(ConflictError, match="not scheduled"):
        complete_fleet_service(
            store, registry, row_int(service, "id"), completed_on="2027-01-16", odometer_km=84600
        )


def test_sweep_driver_checks_moves_by_date(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    create_record(
        store,
        registry,
        "driver-check",
        {
            "code": "DRV-1",
            "facility_id": ids["facility_id"],
            "driver_name": "A. Driver",
            "licence_ref": "LIC-1",
            "checked_on": "2027-01-05",
            "licence_expires_on": "2027-01-20",
        },
    )
    create_record(
        store,
        registry,
        "driver-check",
        {
            "code": "DRV-2",
            "facility_id": ids["facility_id"],
            "driver_name": "B. Picker",
            "licence_ref": "LIC-2",
            "checked_on": "2027-01-05",
            "licence_expires_on": "2028-03-31",
        },
    )
    result = sweep_driver_checks(store, registry, on_date="2027-01-05")
    assert result["moved"] == 1
    checks = {row["code"]: row["status"] for row in list_records(store, registry, "driver-check")}
    assert checks == {"DRV-1": "expiring", "DRV-2": "valid"}
    expired = sweep_driver_checks(store, registry, on_date="2027-01-21")
    assert expired["moved"] == 1
    checks = {row["code"]: row["status"] for row in list_records(store, registry, "driver-check")}
    assert checks == {"DRV-1": "expired", "DRV-2": "valid"}


def test_fleet_reports_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tank = seed_tank(store, registry, ids)
    delivery = seed_delivery(store, registry, ids, row_int(tank, "id"))
    receive_fuel_delivery(store, registry, row_int(delivery, "id"))
    issue_fuel(
        store,
        registry,
        row_int(tank, "id"),
        code="ISSUE-1",
        vehicle_id=ids["vehicle_id"],
        issued_on="2027-01-10",
        litres=120,
        odometer_km=84500,
        driver_name="A. Driver",
    )
    issue_fuel(
        store,
        registry,
        row_int(tank, "id"),
        code="ISSUE-2",
        vehicle_id=ids["vehicle_id"],
        issued_on="2027-01-17",
        litres=120,
        odometer_km=85300,
        driver_name="A. Driver",
    )
    assert tank_levels(store, registry) == [
        {
            "tank_id": row_int(tank, "id"),
            "code": "TANK-D1",
            "fuel_kind": "diesel",
            "status": "active",
            "capacity_litres": 5000,
            "level_litres": 3760,
            "ullage_litres": 1240,
            "level_bp": 7520,
            "low": False,
            "value_cents": 564000,
        }
    ]
    # 120 litres after the first issue over 800 km = 15000 ml/100km.
    assert fuel_consumption(store, registry) == [
        {
            "vehicle_id": ids["vehicle_id"],
            "issues": 2,
            "litres": 240,
            "cost_cents": 36000,
            "distance_km": 800,
            "consumption_ml_per_100km": 15000,
        }
    ]
    assert delivery_summary(store, registry) == [
        {
            "tank_id": row_int(tank, "id"),
            "deliveries": 1,
            "litres": 2000,
            "total_cents": 300000,
            "average_cents_per_litre": 150,
        }
    ]


def test_fleet_due_alerts_and_expiry_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    create_record(
        store,
        registry,
        "fleet-service",
        {
            "code": "SVC-1",
            "vehicle_id": ids["vehicle_id"],
            "kind": "brakes",
            "due_on": "2027-01-20",
            "due_odometer_km": 90000,
        },
    )
    create_record(
        store,
        registry,
        "tyre-record",
        {
            "code": "TYRE-1",
            "vehicle_id": ids["vehicle_id"],
            "position": "rear_left",
            "fitted_on": "2026-09-01",
            "tread_mm_x10": 25,
        },
    )
    create_record(
        store,
        registry,
        "driver-check",
        {
            "code": "DRV-1",
            "facility_id": ids["facility_id"],
            "driver_name": "A. Driver",
            "licence_ref": "LIC-1",
            "checked_on": "2027-01-05",
            "licence_expires_on": "2027-02-01",
            "penalty_points": 3,
        },
    )
    inspection = seed_inspection(store, registry, ids)
    complete_vehicle_inspection(store, registry, row_int(inspection, "id"), checks_passed=23)
    due = services_due(store, registry, on_date="2027-01-20")
    assert [(row["code"], row["due_by"]) for row in due] == [("SVC-1", "date")]
    assert services_due(store, registry, on_date="2027-01-19", odometer_km=90000)[0]["due_by"] == (
        "distance"
    )
    alerts = tyre_alerts(store, registry)
    assert [(row["code"], row["tread_mm_x10"], row["legal"]) for row in alerts] == [
        ("TYRE-1", 25, True)
    ]
    expiry = licence_expiry(store, registry, on_date="2027-01-05")
    assert [(row["code"], row["days_remaining"], row["standing"]) for row in expiry] == [
        ("DRV-1", 27, "expiring")
    ]
    summary = inspection_summary(store, registry)
    assert [(row["code"], row["score_bp"], row["outcome"]) for row in summary] == [
        ("VINSP-1", 9200, "completed")
    ]


def test_fleet_cli_permissions_and_handlers(store: Store, registry: SpecRegistry) -> None:
    assert FLEET_COMMAND_PERMISSIONS == {
        "receive-fuel-delivery": "fleet.write",
        "issue-fuel": "fleet.write",
        "record-odometer": "fleet.write",
        "complete-vehicle-inspection": "fleet.write",
        "complete-fleet-service": "fleet.write",
        "sweep-driver-checks": "fleet.write",
        "fleet-report": "report.view",
    }
    ids = seed_base(store, registry)
    seed_tank(store, registry, ids)
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_fleet_commands(subparsers)
    report_args = parser.parse_args(["fleet-report", "--on", "2027-01-20"])
    report_args.actor = "cli"
    report = report_args.handler(store, registry, report_args)
    assert sorted(report) == [
        "delivery_summary",
        "fuel_consumption",
        "inspections",
        "licence_expiry",
        "services_due",
        "tank_levels",
        "tyre_alerts",
    ]
    assert report["tank_levels"][0]["level_litres"] == 2000
