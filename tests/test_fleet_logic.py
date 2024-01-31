"""Fleet fuel balance, consumption, inspections, services, reports."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.errors import ValidationError
from sortmark.fleet import (
    consumption_ml_per_100km,
    days_of_cover,
    fuel_value_cents,
    inspection_outcome,
    licence_status,
    next_service_due,
    tank_level_bp,
    tank_ullage_litres,
    tyre_life_bp,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_fleet_specs import fleet_registry, fleet_store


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
