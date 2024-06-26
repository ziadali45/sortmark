"""Water arithmetic rules with exact values."""

import pytest

from sortmark.errors import ValidationError
from sortmark.water import (
    days_of_supply,
    dust_rate_litres_per_minute,
    leak_priority,
    quality_verdict,
    source_headroom_bp,
    tank_clean_due,
    tank_fill_bp,
    tank_standing,
    target_progress_bp,
    water_cost_cents,
)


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
