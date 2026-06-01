"""Exact values for the shared integer arithmetic in money.py."""

import pytest

from sortmark.money import (
    bp_share_cents,
    div_half_up,
    kg_value_cents,
    require_non_negative,
    require_positive,
    share_bp,
)
from sortmark.validation import ValidationError


def test_div_half_up_rounds_half_away_from_zero() -> None:
    assert div_half_up(5, 2) == 3
    assert div_half_up(-5, 2) == -3
    assert div_half_up(4, 2) == 2
    assert div_half_up(1, 3) == 0
    assert div_half_up(2, 3) == 1
    assert div_half_up(-2, 3) == -1


def test_div_half_up_rejects_non_positive_denominator() -> None:
    with pytest.raises(ValidationError, match="denominator must be positive"):
        div_half_up(1, 0)
    with pytest.raises(ValidationError, match="denominator must be positive"):
        div_half_up(1, -2)


def test_kg_value_cents_exact() -> None:
    assert kg_value_cents(1_500, 10_000) == 15_000
    assert kg_value_cents(1, 500) == 1  # half a cent rounds up
    assert kg_value_cents(1, 499) == 0
    assert kg_value_cents(0, 10_000) == 0


def test_bp_share_cents_exact() -> None:
    assert bp_share_cents(10_000, 2_100) == 2_100
    assert bp_share_cents(1, 5_000) == 1  # half a cent rounds up
    assert bp_share_cents(1, 4_999) == 0
    assert bp_share_cents(0, 2_100) == 0
    with pytest.raises(ValidationError, match="between 0 and 10000"):
        bp_share_cents(10_000, 10_001)


def test_require_non_negative_rejects_bool_negative_and_float() -> None:
    assert require_non_negative("kg", 0) == 0
    assert require_non_negative("kg", 7) == 7
    for bad in (-1, True):
        with pytest.raises(ValidationError, match="kg must be a non-negative integer"):
            require_non_negative("kg", bad)
    with pytest.raises(ValidationError, match="kg must be a non-negative integer"):
        require_non_negative("kg", 1.5)  # type: ignore[arg-type]


def test_require_positive_rejects_zero_bool_and_float() -> None:
    assert require_positive("quantity", 1) == 1
    assert require_positive("quantity", 250) == 250
    for bad in (0, -3, True):
        with pytest.raises(ValidationError, match="quantity must be a positive integer"):
            require_positive("quantity", bad)
    with pytest.raises(ValidationError, match="quantity must be a positive integer"):
        require_positive("quantity", 2.5)  # type: ignore[arg-type]


def test_money_arithmetic_sweep_invariants() -> None:
    # Deterministic sweep over the rounding surface: half-up division
    # stays within half a unit, bp shares never exceed the whole and
    # complementary shares reconstruct it to within one cent.
    for numerator in range(-500, 501, 37):
        for denominator in (1, 2, 3, 7, 100, 10_000):
            quotient = div_half_up(numerator, denominator)
            assert abs(quotient * denominator - numerator) * 2 <= denominator
    for total in (0, 1, 3, 99, 10_001, 667_485):
        for bp in range(0, 10_001, 733):
            share = bp_share_cents(total, bp)
            assert 0 <= share <= total
            complement = bp_share_cents(total, 10_000 - bp)
            assert abs(share + complement - total) <= 1
    for kg in (0, 1, 999, 12_345):
        for price in (0, 1, 499, 500, 10_000):
            assert kg_value_cents(kg, price) == div_half_up(kg * price, 1_000)


def test_share_bp_floors_and_guards_zero_whole() -> None:
    assert share_bp(1, 3) == 3333
    assert share_bp(2, 3) == 6666
    assert share_bp(3, 3) == 10_000
    assert share_bp(0, 3) == 0
    assert share_bp(5, 0) == 0
    assert share_bp(5, -1) == 0
    assert share_bp(15, 10) == 15_000
