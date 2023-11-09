from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_planning import register_planning
from sortmark.errors import ValidationError
from sortmark.planning import (
    breach_threshold_bp,
    coverage_bp,
    dates_overlap,
    effective_capacity_kg,
    forecast_bias_bp,
    forecast_error_bp,
    freeze_horizon,
    headroom_kg,
    is_within_freeze,
    mape_bp,
    mean_bias_bp,
    required_minutes,
    shortage_kg,
    utilisation_bp,
    variance_bp,
    variance_kg,
)
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    if "production-plan" not in built.names():
        register_planning(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "planning.db")
    opened.migrate(all_migrations())
    if 42 not in opened.applied_migrations():
        opened.migrate(PLANNING_MIGRATIONS)
    yield opened
    opened.close()


def test_variance_exact_values() -> None:
    assert variance_kg(80000, 72000) == -8000
    assert variance_kg(80000, 88000) == 8000
    assert variance_bp(80000, 72000) == -1000
    assert variance_bp(80000, 88000) == 1000
    assert variance_bp(80000, 80000) == 0
    # -1/3 in bp is -3333.33..., half away from zero to -3333.
    assert variance_bp(30000, 20000) == -3333
    # 1/16000 = 0.625 bp, half-up to 1; -0.625 bp to -1.
    assert variance_bp(16000, 16001) == 1
    assert variance_bp(16000, 15999) == -1
    assert variance_bp(0, 0) == 0
    assert variance_bp(0, 5000) == 10000
    with pytest.raises(ValidationError):
        variance_bp(-1, 0)
    with pytest.raises(ValidationError):
        variance_kg(0, -1)


def test_utilisation_and_effective_capacity_exact() -> None:
    # 240 of 2400 minutes down: 100000 * 2160/2400 = 90000 exactly.
    assert effective_capacity_kg(100000, 2400, 240) == 90000
    assert effective_capacity_kg(100000, 2400, 0) == 100000
    assert effective_capacity_kg(100000, 2400, 2400) == 0
    assert effective_capacity_kg(0, 0, 0) == 0
    # 100001 * 2/3 = 66667.33..., half-up to 66667.
    assert effective_capacity_kg(100001, 3, 1) == 66667
    with pytest.raises(ValidationError, match="exceeds"):
        effective_capacity_kg(100000, 2400, 2401)
    assert utilisation_bp(80000, 90000) == 8888
    assert utilisation_bp(90000, 90000) == 10000
    assert utilisation_bp(99000, 90000) == 11000
    assert utilisation_bp(80000, 0) == 0
    assert headroom_kg(90000, 80000) == 10000
    assert headroom_kg(90000, 99000) == -9000


def test_forecast_error_and_mape_exact() -> None:
    assert forecast_error_bp(100000, 90000) == 1000
    assert forecast_error_bp(100000, 110000) == 1000
    assert forecast_bias_bp(100000, 90000) == -1000
    assert forecast_bias_bp(100000, 110000) == 1000
    assert forecast_error_bp(0, 0) == 0
    assert forecast_error_bp(0, 1000) == 10000
    # APEs 10% and 10%: MAPE exactly 1000 bp, bias exactly 0.
    pairs = [(100000, 90000), (50000, 55000)]
    assert mape_bp(pairs) == 1000
    assert mean_bias_bp(pairs) == 0
    # APEs 1/3 and 1/6: mean 1/4 exactly, 2500 bp. Per-period
    # rounding first would give (3333 + 1667) / 2 = 2500 too, so
    # use thirds: 1/3 and 2/3 mean exactly 1/2 = 5000 bp.
    assert mape_bp([(30000, 20000), (30000, 10000)]) == 5000
    assert mean_bias_bp([(30000, 20000), (30000, 10000)]) == -5000
    # Single period 1/16000 = 0.625 bp rounds half-up to 1.
    assert mape_bp([(16000, 16001)]) == 1
    with pytest.raises(ValidationError, match="zero forecast"):
        mape_bp([(0, 1000)])
    with pytest.raises(ValidationError):
        mape_bp([])


def test_coverage_freeze_and_overlap_rules() -> None:
    assert coverage_bp(100000, 80000) == 12500
    assert coverage_bp(70000, 80000) == 8750
    assert coverage_bp(100000, 0) == 0
    assert shortage_kg(70000, 80000) == 10000
    assert shortage_kg(100000, 80000) == 0
    assert required_minutes(80000, 60000) == 80
    assert required_minutes(61000, 60000) == 61
    assert required_minutes(0, 60000) == 0
    with pytest.raises(ValidationError):
        required_minutes(80000, 0)
    assert dates_overlap("2027-01-04", "2027-01-10", "2027-01-10", "2027-01-12")
    assert not dates_overlap("2027-01-04", "2027-01-10", "2027-01-11", "2027-01-12")
    with pytest.raises(ValidationError):
        dates_overlap("2027-01-10", "2027-01-04", "2027-01-04", "2027-01-10")
    # Two-day freeze from Monday locks Monday and Tuesday.
    assert freeze_horizon("2027-01-04", 2) == "2027-01-05"
    assert is_within_freeze("2027-01-04", 2, "2027-01-05")
    assert not is_within_freeze("2027-01-04", 2, "2027-01-06")
    assert not is_within_freeze("2027-01-04", 0, "2027-01-04")
    assert breach_threshold_bp(-1000, 1000)
    assert breach_threshold_bp(1000, 1000)
    assert not breach_threshold_bp(999, 1000)
    assert not breach_threshold_bp(0, 0)
