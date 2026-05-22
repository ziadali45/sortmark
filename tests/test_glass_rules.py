"""Glass colour mix, contamination, sorter and bunker rules."""

import pytest

from sortmark.glass import (
    bunker_fill_bp,
    bunker_headroom_kg,
    bunker_standing,
    check_verdict,
    colour_kg,
    colour_mix_total_bp,
    contamination_total_bp,
    dominant_colour,
    grade_accepts_colour,
    grade_limits_bp,
    lot_verdict,
    purity_standing,
    sorter_reject_bp,
    sorter_yield_bp,
    stock_after_kg,
    validate_colour_mix,
    validate_sort_balance,
)
from sortmark.validation import ValidationError


def test_colour_mix_must_sum_to_whole_lot() -> None:
    assert colour_mix_total_bp(7000, 2000, 800, 200) == 10000
    assert validate_colour_mix(7000, 2000, 800, 200) == 10000
    assert validate_colour_mix(10000, 0, 0, 0) == 10000
    with pytest.raises(ValidationError):
        validate_colour_mix(7000, 2000, 800, 199)
    with pytest.raises(ValidationError):
        validate_colour_mix(7000, 2000, 800, 201)
    with pytest.raises(ValidationError):
        colour_mix_total_bp(10001, 0, 0, 0)


def test_dominant_colour_needs_sixty_percent() -> None:
    assert dominant_colour(7000, 2000, 800, 200) == "clear"
    assert dominant_colour(6000, 2000, 1000, 1000) == "clear"
    assert dominant_colour(2000, 6500, 1000, 500) == "green"
    assert dominant_colour(1000, 1500, 7500, 0) == "amber"
    assert dominant_colour(4000, 3500, 2000, 500) == "mixed"
    assert dominant_colour(5999, 2000, 1000, 1001) == "mixed"
    assert dominant_colour(1000, 1000, 1000, 7000) == "mixed"


def test_colour_kg_rounds_half_up_once() -> None:
    assert colour_kg(20000, 7000) == 14000
    assert colour_kg(333, 5000) == 167
    assert colour_kg(1, 1) == 0
    assert colour_kg(0, 10000) == 0


def test_furnace_grade_limits_and_colours() -> None:
    assert grade_limits_bp("flint") == (100, 10, 5)
    assert grade_limits_bp("green_container") == (200, 25, 10)
    assert grade_limits_bp("amber_container") == (200, 25, 10)
    assert grade_limits_bp("mixed_melt") == (500, 100, 50)
    assert grade_limits_bp("aggregate") == (2000, 500, 200)
    with pytest.raises(ValidationError):
        grade_limits_bp("window")
    assert grade_accepts_colour("flint", "clear") is True
    assert grade_accepts_colour("flint", "green") is False
    assert grade_accepts_colour("green_container", "clear") is True
    assert grade_accepts_colour("green_container", "amber") is False
    assert grade_accepts_colour("amber_container", "amber") is True
    assert grade_accepts_colour("mixed_melt", "mixed") is True
    assert grade_accepts_colour("aggregate", "mixed") is True


def test_check_verdict_flint_boundaries() -> None:
    assert contamination_total_bp(10, 5, 85) == 100
    assert check_verdict("flint", 5, 2, 50, 100) == "pass"
    assert check_verdict("flint", 10, 5, 85, 0) == "marginal"
    assert check_verdict("flint", 8, 0, 0, 0) == "marginal"
    assert check_verdict("flint", 11, 0, 0, 0) == "fail"
    assert check_verdict("flint", 0, 6, 0, 0) == "fail"
    assert check_verdict("flint", 5, 2, 100, 0) == "fail"
    assert check_verdict("flint", 0, 0, 0, 501) == "fail"
    assert check_verdict("flint", 0, 0, 0, 400) == "marginal"
    assert check_verdict("flint", 0, 0, 0, 399) == "pass"


def test_check_verdict_looser_grades() -> None:
    assert check_verdict("green_container", 19, 7, 100, 0) == "pass"
    assert check_verdict("green_container", 20, 0, 0, 0) == "marginal"
    assert check_verdict("green_container", 26, 0, 0, 0) == "fail"
    assert check_verdict("aggregate", 400, 100, 1000, 0) == "marginal"
    assert check_verdict("aggregate", 100, 50, 500, 0) == "pass"
    with pytest.raises(ValidationError):
        check_verdict("window", 0, 0, 0, 0)


def test_lot_verdict_against_source_limit() -> None:
    assert lot_verdict(399, 500) == "accepted"
    assert lot_verdict(400, 500) == "marginal"
    assert lot_verdict(500, 500) == "marginal"
    assert lot_verdict(501, 500) == "rejected"
    assert lot_verdict(0, 0) == "accepted"
    assert lot_verdict(1, 0) == "rejected"


def test_sorter_yield_and_reject_rates_floor() -> None:
    assert sorter_yield_bp(17000, 20000) == 8500
    assert sorter_yield_bp(1, 3) == 3333
    assert sorter_yield_bp(0, 0) == 0
    assert sorter_reject_bp(2000, 1000, 20000) == 1500
    assert sorter_reject_bp(1, 0, 3) == 3333
    with pytest.raises(ValidationError):
        sorter_yield_bp(20001, 20000)
    with pytest.raises(ValidationError):
        sorter_reject_bp(15000, 6000, 20000)


def test_sort_balance_must_be_exact() -> None:
    assert validate_sort_balance(20000, 17000, 2000, 1000) == 20000
    with pytest.raises(ValidationError):
        validate_sort_balance(20000, 17000, 2000, 999)
    with pytest.raises(ValidationError):
        validate_sort_balance(0, 0, 0, 0)


def test_purity_standing_boundaries() -> None:
    assert purity_standing(10000) == "furnace_ready"
    assert purity_standing(9800) == "furnace_ready"
    assert purity_standing(9799) == "blend_only"
    assert purity_standing(9500) == "blend_only"
    assert purity_standing(9499) == "downgrade"
    assert purity_standing(9000) == "downgrade"
    assert purity_standing(8999) == "reprocess"
    assert purity_standing(0) == "reprocess"


def test_bunker_headroom_fill_and_standing() -> None:
    assert bunker_headroom_kg(100000, 30000) == 70000
    assert bunker_headroom_kg(100000, 100000) == 0
    with pytest.raises(ValidationError):
        bunker_headroom_kg(100000, 100001)
    assert bunker_fill_bp(100000, 30000) == 3000
    assert bunker_fill_bp(3, 1) == 3333
    assert bunker_standing(100000, 0) == "empty"
    assert bunker_standing(100000, 1) == "filling"
    assert bunker_standing(100000, 89999) == "filling"
    assert bunker_standing(100000, 90000) == "near_full"
    assert bunker_standing(100000, 100000) == "full"


def test_stock_balance_never_negative() -> None:
    assert stock_after_kg(30000, 5000, 35000) == 0
    assert stock_after_kg(0, 17000, 0) == 17000
    assert stock_after_kg(17000, 0, 4000) == 13000
    with pytest.raises(ValidationError):
        stock_after_kg(30000, 0, 30001)
