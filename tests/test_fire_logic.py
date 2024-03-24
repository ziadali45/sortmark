"""Fire prevention arithmetic, operations, reports and CLI wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_fire_specs import fire_registry, fire_store

from sortmark.errors import ValidationError
from sortmark.fire import (
    alarm_pass_bp,
    extinguisher_due,
    hot_load_band,
    hydrant_adequate,
    next_service_date,
    pressure_ok,
    thermal_severity,
    watch_checks_required,
    watch_coverage_bp,
    zone_risk_score,
    zone_stock_bp,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return fire_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = fire_store(tmp_path / "fire-logic.db")
    yield opened
    opened.close()


def test_zone_stock_and_risk_score_exact() -> None:
    assert zone_stock_bp(80000, 40000) == 5000
    assert zone_stock_bp(80000, 0) == 0
    assert zone_stock_bp(30000, 10000) == 3333
    # High rating weight 4 at half fill: 4 * 5000 // 100.
    assert zone_risk_score("high", 80000, 40000) == 200
    assert zone_risk_score("low", 80000, 80000) == 100
    assert zone_risk_score("medium", 80000, 0) == 0
    with pytest.raises(ValidationError):
        zone_stock_bp(0, 0)
    with pytest.raises(ValidationError):
        zone_stock_bp(1000, 1001)
    with pytest.raises(ValidationError):
        zone_risk_score("extreme", 1000, 500)


def test_extinguisher_due_pressure_and_service_date() -> None:
    assert extinguisher_due("2027-01-01", "2027-01-02") == "overdue"
    assert extinguisher_due("2027-01-31", "2027-01-01") == "due_soon"
    assert extinguisher_due("2027-02-01", "2027-01-01") == "ok"
    assert pressure_ok(8000) is True
    assert pressure_ok(7999) is False
    assert next_service_date("foam", "2026-06-01") == "2027-06-01"
    assert next_service_date("co2", "2028-02-29") == "2029-02-28"
    with pytest.raises(ValidationError):
        pressure_ok(10001)
    with pytest.raises(ValidationError):
        next_service_date("halon", "2026-06-01")


def test_alarm_pass_and_hydrant_adequacy() -> None:
    assert alarm_pass_bp(40, 2) == 9500
    assert alarm_pass_bp(3, 1) == 6666
    assert alarm_pass_bp(0, 0) == 0
    assert hydrant_adequate(1000, 15) is True
    assert hydrant_adequate(999, 15) is False
    assert hydrant_adequate(1500, 14) is False
    with pytest.raises(ValidationError):
        alarm_pass_bp(2, 3)


def test_thermal_severity_and_hot_load_bands() -> None:
    assert thermal_severity(700, 700) == "none"
    assert thermal_severity(701, 700) == "watch"
    assert thermal_severity(800, 700) == "urgent"
    assert thermal_severity(1000, 700) == "critical"
    assert hot_load_band(499) == "warm"
    assert hot_load_band(500) == "hot"
    assert hot_load_band(800) == "burning"


def test_watch_checks_and_coverage() -> None:
    assert watch_checks_required(480) == 8
    assert watch_checks_required(481) == 9
    assert watch_checks_required(90, 30) == 3
    assert watch_coverage_bp(6, 8) == 7500
    assert watch_coverage_bp(9, 8) == 10000
    assert watch_coverage_bp(0, 0) == 10000
    with pytest.raises(ValidationError):
        watch_checks_required(0)
