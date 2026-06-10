"""Paper moisture, grading, yield and stock rules."""

import pytest

from sortmark.paper import (
    bale_grade_band,
    bale_verdict,
    brightness_standing,
    corrected_weight_g,
    dry_fibre_rate_bp,
    dry_weight_g,
    fibre_yield_bp,
    lot_fill_bp,
    lot_headroom_g,
    lot_standing,
    moisture_bp_from_sample,
    moisture_excess_bp,
    net_weight_g,
    pulper_consistency_bp,
    repulp_loss_bp,
    stock_after_g,
    validate_repulp_balance,
    water_weight_g,
)
from sortmark.validation import ValidationError


def test_net_weight_refuses_tare_that_wins() -> None:
    assert net_weight_g(20500000, 500000) == 20000000
    assert net_weight_g(1000, 0) == 1000
    with pytest.raises(ValidationError):
        net_weight_g(1000, 1000)
    with pytest.raises(ValidationError):
        net_weight_g(0, 0)


def test_dry_and_water_weights_round_half_up_once() -> None:
    assert dry_weight_g(500000, 1200) == 440000
    assert dry_weight_g(500000, 1000) == 450000
    assert dry_weight_g(333, 5000) == 167
    assert dry_weight_g(0, 10000) == 0
    assert water_weight_g(500000, 1200) == 60000
    assert water_weight_g(333, 5000) == 167
    with pytest.raises(ValidationError):
        dry_weight_g(1000, 10001)


def test_corrected_weight_preserves_dry_fibre() -> None:
    assert corrected_weight_g(500000, 1200, 1000) == 488889
    assert corrected_weight_g(500000, 1000, 1000) == 500000
    assert corrected_weight_g(500000, 500, 1000) == 527778
    assert corrected_weight_g(20000000, 1000, 1000) == 20000000
    with pytest.raises(ValidationError):
        corrected_weight_g(500000, 1000, 10000)


def test_moisture_from_sample_floors() -> None:
    assert moisture_bp_from_sample(1000, 880) == 1200
    assert moisture_bp_from_sample(1000, 900) == 1000
    assert moisture_bp_from_sample(3, 2) == 3333
    assert moisture_bp_from_sample(1000, 1000) == 0
    with pytest.raises(ValidationError):
        moisture_bp_from_sample(1000, 1001)
    with pytest.raises(ValidationError):
        moisture_bp_from_sample(0, 0)


def test_moisture_excess_and_dry_rate() -> None:
    assert moisture_excess_bp(1500, 1200) == 300
    assert moisture_excess_bp(1200, 1200) == 0
    assert moisture_excess_bp(900, 1200) == 0
    assert dry_fibre_rate_bp(18000000, 20000000) == 9000
    assert dry_fibre_rate_bp(1, 3) == 3333
    with pytest.raises(ValidationError):
        dry_fibre_rate_bp(4, 3)


def test_bale_verdict_against_grade_limits() -> None:
    limits = (1200, 100, 300)
    assert bale_verdict(900, 50, 100, *limits) == "accepted"
    assert bale_verdict(959, 79, 239, *limits) == "accepted"
    assert bale_verdict(960, 50, 100, *limits) == "marginal"
    assert bale_verdict(1200, 100, 300, *limits) == "marginal"
    assert bale_verdict(1201, 50, 100, *limits) == "rejected"
    assert bale_verdict(900, 101, 100, *limits) == "rejected"
    assert bale_verdict(900, 50, 301, *limits) == "rejected"
    assert bale_verdict(0, 0, 0, 0, 0, 0) == "accepted"
    assert bale_verdict(1, 0, 0, 0, 0, 0) == "rejected"


def test_bale_grade_band_boundaries() -> None:
    assert bale_grade_band(25, 100) == "premium"
    assert bale_grade_band(26, 100) == "standard"
    assert bale_grade_band(100, 300) == "standard"
    assert bale_grade_band(101, 300) == "downgrade"
    assert bale_grade_band(300, 800) == "downgrade"
    assert bale_grade_band(301, 800) == "reject"
    assert bale_grade_band(0, 801) == "reject"


def test_pulper_consistency_floors() -> None:
    assert pulper_consistency_bp(18000000, 90000) == 1666
    assert pulper_consistency_bp(1000000, 9000) == 1000
    assert pulper_consistency_bp(0, 9000) == 0
    assert pulper_consistency_bp(1000000, 0) == 10000


def test_repulp_yield_loss_and_balance() -> None:
    assert fibre_yield_bp(17000000, 20000000) == 8500
    assert fibre_yield_bp(1, 3) == 3333
    assert fibre_yield_bp(0, 0) == 0
    assert repulp_loss_bp(2000000, 1000000, 20000000) == 1500
    assert repulp_loss_bp(1, 0, 3) == 3333
    assert validate_repulp_balance(20000000, 17000000, 2000000, 1000000) == 20000000
    with pytest.raises(ValidationError):
        fibre_yield_bp(20000001, 20000000)
    with pytest.raises(ValidationError):
        repulp_loss_bp(15000000, 6000000, 20000000)
    with pytest.raises(ValidationError):
        validate_repulp_balance(20000000, 17000000, 2000000, 999999)
    with pytest.raises(ValidationError):
        validate_repulp_balance(0, 0, 0, 0)


def test_brightness_standing_boundaries() -> None:
    assert brightness_standing(10000) == "white"
    assert brightness_standing(8000) == "white"
    assert brightness_standing(7999) == "bright"
    assert brightness_standing(6000) == "bright"
    assert brightness_standing(5999) == "brown"
    assert brightness_standing(4000) == "brown"
    assert brightness_standing(3999) == "dark"
    assert brightness_standing(0) == "dark"


def test_lot_headroom_fill_and_standing() -> None:
    assert lot_headroom_g(500000000, 17000000) == 483000000
    assert lot_headroom_g(1000, 1000) == 0
    with pytest.raises(ValidationError):
        lot_headroom_g(1000, 1001)
    assert lot_fill_bp(500000000, 17000000) == 340
    assert lot_fill_bp(3, 1) == 3333
    assert lot_standing(1000, 0) == "empty"
    assert lot_standing(1000, 1) == "filling"
    assert lot_standing(100000, 89999) == "filling"
    assert lot_standing(100000, 90000) == "near_full"
    assert lot_standing(1000, 1000) == "full"


def test_stock_balance_never_negative() -> None:
    assert stock_after_g(17000000, 0, 17000000) == 0
    assert stock_after_g(0, 17000000, 0) == 17000000
    assert stock_after_g(7000000, 10000000, 0) == 17000000
    with pytest.raises(ValidationError):
        stock_after_g(17000000, 0, 17000001)
