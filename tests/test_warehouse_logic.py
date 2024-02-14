"""Warehouse arithmetic, operations, reports and CLI wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_warehouse_specs import warehouse_registry, warehouse_store

from sortmark.errors import ValidationError
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.warehouse import (
    bay_free_kg,
    bay_utilisation_bp,
    count_variance,
    pile_kg,
    slot_end_minute,
    slots_overlap,
)


@pytest.fixture()
def registry() -> SpecRegistry:
    return warehouse_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = warehouse_store(tmp_path / "warehouse-logic.db")
    yield opened
    opened.close()


def test_pile_kg_rounds_half_up_once() -> None:
    assert pile_kg(800, 500) == 40000
    assert pile_kg(801, 505) == 40451
    assert pile_kg(1, 5) == 1
    assert pile_kg(0, 500) == 0
    with pytest.raises(ValidationError):
        pile_kg(-1, 500)
    with pytest.raises(ValidationError):
        pile_kg(800, 0)


def test_bay_free_and_utilisation() -> None:
    assert bay_free_kg(100000, 40000) == 60000
    assert bay_free_kg(100000, 100000) == 0
    assert bay_utilisation_bp(100000, 40000) == 4000
    assert bay_utilisation_bp(30000, 10000) == 3333
    assert bay_utilisation_bp(100000, 0) == 0
    with pytest.raises(ValidationError):
        bay_free_kg(0, 0)
    with pytest.raises(ValidationError):
        bay_free_kg(1000, 1001)


def test_count_variance_signed_exact() -> None:
    short = count_variance(book_kg=40000, counted_kg=38500, unit_value_cents_per_tonne=12000)
    assert short.variance_kg == -1500
    assert short.variance_bp == -375
    assert short.variance_cents == -18000
    over = count_variance(book_kg=10000, counted_kg=10250, unit_value_cents_per_tonne=8000)
    assert over.variance_kg == 250
    assert over.variance_bp == 250
    assert over.variance_cents == 2000
    empty_book = count_variance(book_kg=0, counted_kg=500, unit_value_cents_per_tonne=1000)
    assert empty_book.variance_bp == 0
    assert empty_book.variance_cents == 500
    with pytest.raises(ValidationError):
        count_variance(book_kg=-1, counted_kg=0, unit_value_cents_per_tonne=0)


def test_slot_minutes_and_overlap() -> None:
    assert slot_end_minute(540, 60) == 600
    assert slot_end_minute(1430, 60) == 1440
    assert slots_overlap(540, 60, 570, 60) is True
    assert slots_overlap(540, 60, 600, 60) is False
    assert slots_overlap(600, 60, 540, 60) is False
    with pytest.raises(ValidationError):
        slot_end_minute(1440, 60)
    with pytest.raises(ValidationError):
        slot_end_minute(540, 0)
