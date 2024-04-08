"""Packaging arithmetic, operations, reports and CLI wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_packaging_specs import packaging_registry, packaging_store

from sortmark.errors import ValidationError
from sortmark.packaging import (
    count_variance,
    days_of_stock,
    label_yield_bp,
    pallet_deposit_cents,
    reorder_needed,
    stock_value_cents,
    usage_per_bale_milli,
    waste_bp,
    weighted_unit_cost_cents,
    wrap_verdict,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return packaging_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = packaging_store(tmp_path / "packaging-logic.db")
    yield opened
    opened.close()


def test_usage_per_bale_and_waste_exact() -> None:
    assert usage_per_bale_milli(5, 40) == 125
    assert usage_per_bale_milli(1, 3) == 333
    assert usage_per_bale_milli(2, 3) == 667
    assert waste_bp(1, 5) == 2000
    assert waste_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        usage_per_bale_milli(5, 0)
    with pytest.raises(ValidationError):
        waste_bp(6, 5)


def test_weighted_cost_value_and_reorder() -> None:
    # 50 at 1200 plus 50 at 1400 blends to 1300 exactly.
    assert weighted_unit_cost_cents(50, 1200, 50, 1400) == 1300
    assert weighted_unit_cost_cents(0, 0, 10, 999) == 999
    assert weighted_unit_cost_cents(3, 100, 1, 101) == 100
    assert stock_value_cents(45, 1300) == 58500
    assert reorder_needed(10, 10) is True
    assert reorder_needed(11, 10) is False


def test_days_of_stock_and_label_yield() -> None:
    assert days_of_stock(45, 5, 10) == 90
    assert days_of_stock(10, 3, 7) == 23
    assert days_of_stock(10, 0, 7) == -1
    assert label_yield_bp(450, 500) == 9000
    assert label_yield_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        label_yield_bp(501, 500)


def test_wrap_verdict_and_pallet_deposit() -> None:
    assert wrap_verdict(4, 4, 6000) == "pass"
    assert wrap_verdict(3, 4, 9000) == "fail"
    assert wrap_verdict(6, 4, 5999) == "fail"
    assert pallet_deposit_cents(100, 5, 1500) == 142500
    assert count_variance(45, 43) == -2
    assert count_variance(45, 47) == 2
    with pytest.raises(ValidationError):
        pallet_deposit_cents(10, 11, 1500)
    with pytest.raises(ValidationError):
        wrap_verdict(4, 4, 10001)
