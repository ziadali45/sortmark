"""Collections arithmetic, operations, reports and CLI wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_collections_specs import collections_registry, collections_store

from sortmark.collections import (
    completion_bp,
    container_fill_bp,
    kg_per_stop,
    missed_rate_bp,
    net_weight_kg,
    next_due_date,
    overdue_days,
    overtime_minutes,
    yield_bp,
)
from sortmark.errors import ValidationError
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return collections_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = collections_store(tmp_path / "collections-logic.db")
    yield opened
    opened.close()


def test_completion_yield_and_kg_per_stop() -> None:
    assert completion_bp(3, 4) == 7500
    assert completion_bp(0, 0) == 0
    assert yield_bp(1800, 2000) == 9000
    assert yield_bp(2100, 2000) == 10500
    assert kg_per_stop(1800, 3) == 600
    assert kg_per_stop(1000, 3) == 333
    with pytest.raises(ValidationError):
        completion_bp(5, 4)
    with pytest.raises(ValidationError):
        kg_per_stop(100, 0)


def test_missed_rate_and_container_fill() -> None:
    assert missed_rate_bp(1, 4) == 2500
    assert missed_rate_bp(0, 0) == 0
    assert container_fill_bp(6000, 8000) == 7500
    assert container_fill_bp(0, 8000) == 0
    with pytest.raises(ValidationError):
        container_fill_bp(8001, 8000)


def test_net_weight_overtime_and_due_dates() -> None:
    assert net_weight_kg(18000, 16000) == 2000
    assert overtime_minutes(480) == 0
    assert overtime_minutes(540) == 60
    assert next_due_date("2027-01-06", 7) == "2027-01-13"
    assert overdue_days("2027-01-13", "2027-01-15") == 2
    assert overdue_days("2027-01-13", "2027-01-10") == 0
    with pytest.raises(ValidationError):
        net_weight_kg(100, 101)
