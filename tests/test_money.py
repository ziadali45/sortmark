"""Exact values for the shared integer arithmetic in money.py."""

import pytest

from sortmark.errors import ValidationError
from sortmark.money import bp_share_cents, div_half_up, kg_value_cents, require_non_negative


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


def test_require_non_negative_rejects_bool_negative_and_float() -> None:
    assert require_non_negative("kg", 0) == 0
    assert require_non_negative("kg", 7) == 7
    for bad in (-1, True):
        with pytest.raises(ValidationError, match="kg must be a non-negative integer"):
            require_non_negative("kg", bad)
    with pytest.raises(ValidationError, match="kg must be a non-negative integer"):
        require_non_negative("kg", 1.5)  # type: ignore[arg-type]
