"""Tyre pure rules: wear grading, shred split, exact rounding."""

import pytest

from sortmark.tyres import (
    average_tyre_grams,
    effective_lot_price_cents_per_kg,
    grams_value_cents,
    over_wear_limit,
    recovered_grams,
    shred_recovery_bp,
    shred_share_bp,
    shred_waste_bp,
    shred_waste_grams,
    stage_recovery_bp,
    throughput_grams_per_hour,
    tyre_lot_value_cents,
    usable_grams_after_wear,
    wear_grade_for_wear,
    wear_grade_share_bp,
    worn_grams,
)
from sortmark.validation import ValidationError


def test_usable_grams_round_half_up_once() -> None:
    assert usable_grams_after_wear(1000000, 4000) == 600000
    assert usable_grams_after_wear(1001000, 333) == 967667
    assert usable_grams_after_wear(1000, 5) == 1000
    assert usable_grams_after_wear(0, 4000) == 0
    assert usable_grams_after_wear(500000, 10000) == 0
    assert worn_grams(1000000, 4000) == 400000
    assert worn_grams(1001000, 333) == 33333


def test_wear_grade_band_edges_belong_to_better_grade() -> None:
    assert wear_grade_for_wear(0) == "retread"
    assert wear_grade_for_wear(2000) == "retread"
    assert wear_grade_for_wear(2001) == "standard"
    assert wear_grade_for_wear(5000) == "standard"
    assert wear_grade_for_wear(5001) == "shred"
    assert wear_grade_for_wear(8000) == "shred"
    assert wear_grade_for_wear(8001) == "reject"
    assert wear_grade_for_wear(10000) == "reject"


def test_wear_grade_shares_and_lot_value() -> None:
    assert wear_grade_share_bp("retread") == 10000
    assert wear_grade_share_bp("standard") == 8500
    assert wear_grade_share_bp("shred") == 6000
    assert wear_grade_share_bp("reject") == 0
    assert tyre_lot_value_cents(600000, 12, "standard") == 6120
    assert tyre_lot_value_cents(600000, 12, "retread") == 7200
    assert tyre_lot_value_cents(600000, 12, "shred") == 4320
    assert tyre_lot_value_cents(600000, 12, "reject") == 0
    assert tyre_lot_value_cents(333333, 10, "standard") == 2833
    assert effective_lot_price_cents_per_kg(12, "standard") == 10
    assert effective_lot_price_cents_per_kg(12, "retread") == 12
    assert effective_lot_price_cents_per_kg(12, "shred") == 7


def test_over_wear_limit_at_limit_passes() -> None:
    assert over_wear_limit(8500, 8500) is False
    assert over_wear_limit(8501, 8500) is True
    assert over_wear_limit(4000, 8500) is False


def test_average_tyre_and_grams_value() -> None:
    assert average_tyre_grams(1000000, 100) == 10000
    assert average_tyre_grams(1000001, 3) == 333334
    assert grams_value_cents(360000, 55) == 19800
    assert grams_value_cents(1500, 45) == 68
    assert grams_value_cents(0, 45) == 0


def test_shred_waste_and_recovered_grams() -> None:
    assert shred_waste_grams(600000, 360000, 90000, 60000) == 90000
    assert shred_waste_grams(600000, 600000, 0, 0) == 0
    assert recovered_grams(360000, 90000, 60000) == 510000
    assert recovered_grams(0, 0, 0) == 0
    with pytest.raises(ValidationError):
        shred_waste_grams(600000, 450001, 90000, 60000)
    with pytest.raises(ValidationError):
        shred_waste_grams(600000, -1, 90000, 60000)


def test_shred_shares_floor_never_overstate() -> None:
    assert shred_share_bp(600000, 360000) == 6000
    assert shred_share_bp(600000, 90000) == 1500
    assert shred_share_bp(600000, 60000) == 1000
    assert shred_share_bp(3, 1) == 3333
    assert shred_share_bp(600000, 0) == 0
    assert shred_recovery_bp(600000, 360000, 90000, 60000) == 8500
    assert shred_waste_bp(600000, 360000, 90000, 60000) == 1500
    assert shred_recovery_bp(3, 1, 1, 0) == 6666
    with pytest.raises(ValidationError):
        shred_share_bp(600000, 600001)
    with pytest.raises(ValidationError):
        shred_share_bp(0, 0)


def test_throughput_and_stage_recovery() -> None:
    assert throughput_grams_per_hour(600000, 120) == 300000
    assert throughput_grams_per_hour(100000, 7) == 857143
    assert throughput_grams_per_hour(0, 60) == 0
    assert stage_recovery_bp(360000, 1000000) == 3600
    assert stage_recovery_bp(1, 3) == 3333
    with pytest.raises(ValidationError):
        throughput_grams_per_hour(600000, 0)
    with pytest.raises(ValidationError):
        stage_recovery_bp(1000001, 1000000)


def test_rule_validation_is_exact() -> None:
    with pytest.raises(ValidationError):
        usable_grams_after_wear(-1, 4000)
    with pytest.raises(ValidationError):
        usable_grams_after_wear(1000, 10001)
    with pytest.raises(ValidationError):
        wear_grade_for_wear(-1)
    with pytest.raises(ValidationError):
        wear_grade_share_bp("premium")
    with pytest.raises(ValidationError):
        tyre_lot_value_cents(600000, -12, "standard")
    with pytest.raises(ValidationError):
        average_tyre_grams(1000000, 0)
