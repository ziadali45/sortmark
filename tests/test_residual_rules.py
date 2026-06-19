"""Cell capacity, credit pricing and verdict rules, exact values."""

import pytest

from sortmark.residual import (
    cell_days_to_full,
    cell_fill_bp,
    cell_remaining_kg,
    cell_standing,
    credit_value_cents,
    divertible_kg,
    flare_verdict,
    leachate_verdict,
    remaining_residual_kg,
)
from sortmark.validation import ValidationError


def test_cell_remaining_fill_and_standing() -> None:
    assert cell_remaining_kg(100000, 92500) == 7500
    assert cell_remaining_kg(100000, 0) == 100000
    assert cell_remaining_kg(100000, 100000) == 0
    assert cell_fill_bp(100000, 92500) == 9250
    assert cell_fill_bp(3, 1) == 3333
    assert cell_standing(100000, 0) == "empty"
    assert cell_standing(100000, 50000) == "filling"
    assert cell_standing(100000, 89999) == "filling"
    assert cell_standing(100000, 90000) == "near_full"
    assert cell_standing(100000, 100000) == "full"
    with pytest.raises(ValidationError):
        cell_remaining_kg(100000, 100001)
    with pytest.raises(ValidationError):
        cell_fill_bp(0, 0)


def test_cell_days_to_full_floors() -> None:
    assert cell_days_to_full(100000, 92500, 3000) == 2
    assert cell_days_to_full(100000, 91000, 3000) == 3
    assert cell_days_to_full(100000, 100000, 3000) == 0
    with pytest.raises(ValidationError):
        cell_days_to_full(100000, 0, 0)


def test_divertible_and_remaining_residual() -> None:
    assert divertible_kg(12000, 2500) == 3000
    assert remaining_residual_kg(12000, 2500) == 9000
    assert divertible_kg(12000, 0) == 0
    assert remaining_residual_kg(12000, 10000) == 0
    # 333 kg at 3333 bp is 110.9889 kg, rounded half up.
    assert divertible_kg(333, 3333) == 111
    assert remaining_residual_kg(333, 3333) == 222
    with pytest.raises(ValidationError):
        divertible_kg(12000, 10001)


def test_credit_value_with_and_without_bonus() -> None:
    assert credit_value_cents(25000, 3200) == 80000
    assert credit_value_cents(25000, 3200, 500) == 84000
    assert credit_value_cents(25000, 3200, 10000) == 160000
    assert credit_value_cents(333, 1000) == 333
    assert credit_value_cents(1, 500) == 1
    assert credit_value_cents(0, 3200, 500) == 0
    with pytest.raises(ValidationError):
        credit_value_cents(25000, 3200, 10001)


def test_leachate_verdict_bands() -> None:
    assert leachate_verdict(72, 100, 500) == "pass"
    assert leachate_verdict(64, 449, 1799) == "pass"
    assert leachate_verdict(63, 100, 500) == "marginal"
    assert leachate_verdict(87, 100, 500) == "marginal"
    assert leachate_verdict(72, 450, 500) == "marginal"
    assert leachate_verdict(72, 100, 1800) == "marginal"
    assert leachate_verdict(59, 100, 500) == "fail"
    assert leachate_verdict(91, 100, 500) == "fail"
    assert leachate_verdict(72, 501, 500) == "fail"
    assert leachate_verdict(72, 100, 2001) == "fail"


def test_flare_verdict_bands() -> None:
    assert flare_verdict(5000, 1000, 1400) == "pass"
    assert flare_verdict(3500, 950, 1200) == "pass"
    assert flare_verdict(5000, 949, 1400) == "marginal"
    assert flare_verdict(3499, 1000, 1400) == "marginal"
    assert flare_verdict(5000, 1000, 1199) == "marginal"
    assert flare_verdict(5000, 849, 1400) == "fail"
    assert flare_verdict(2499, 1000, 1400) == "fail"
    with pytest.raises(ValidationError):
        flare_verdict(5000, 1000, 1441)
    with pytest.raises(ValidationError):
        flare_verdict(10001, 1000, 1400)
