"""Timber pure rules: grade bands, moisture, yield, pricing."""

import pytest

from sortmark.errors import ValidationError
from sortmark.timber import (
    ash_standing,
    biomass_energy_mj,
    chip_loss_bp,
    chip_yield_bp,
    contamination_bp_from_sample,
    contamination_deduction_cents,
    corrected_weight_g,
    dry_fibre_rate_bp,
    dry_weight_g,
    energy_value_cents,
    grade_band_allowed,
    grade_band_rank,
    gram_value_cents,
    lot_fill_bp,
    lot_headroom_g,
    lot_purchase_cents,
    lot_standing,
    lot_verdict,
    moisture_bp_from_sample,
    moisture_excess_bp,
    mulch_yield_bp,
    net_weight_g,
    price_mulch_sale,
    price_timber_shipment,
    stock_after_g,
    target_attainment_bp,
    target_standing,
    timber_grade_band,
    validate_chip_balance,
    water_weight_g,
)


def test_net_dry_and_water_weights() -> None:
    assert net_weight_g(20500000, 500000) == 20000000
    assert dry_weight_g(20000000, 2000) == 16000000
    assert water_weight_g(20000000, 2000) == 4000000
    assert dry_weight_g(1000001, 3333) == 666701
    with pytest.raises(ValidationError):
        net_weight_g(500000, 500000)
    with pytest.raises(ValidationError):
        dry_weight_g(1000, 10001)


def test_moisture_correction_both_directions() -> None:
    assert corrected_weight_g(10000000, 3000, 2000) == 8750000
    assert corrected_weight_g(10000000, 1000, 2000) == 11250000
    assert corrected_weight_g(10000000, 2000, 2000) == 10000000
    assert moisture_excess_bp(4000, 3500) == 500
    assert moisture_excess_bp(3000, 3500) == 0
    with pytest.raises(ValidationError):
        corrected_weight_g(1000, 2000, 10000)


def test_sample_shares_floored() -> None:
    assert moisture_bp_from_sample(1000, 750) == 2500
    assert moisture_bp_from_sample(999, 700) == 2992
    assert contamination_bp_from_sample(1000, 30) == 300
    assert contamination_bp_from_sample(999, 30) == 300
    with pytest.raises(ValidationError):
        moisture_bp_from_sample(1000, 1001)
    with pytest.raises(ValidationError):
        contamination_bp_from_sample(1000, 1001)


def test_grade_bands_clean_painted_treated() -> None:
    assert timber_grade_band(0, 0) == "clean"
    assert timber_grade_band(100, 100) == "clean"
    assert timber_grade_band(101, 0) == "painted"
    assert timber_grade_band(9000, 0) == "painted"
    assert timber_grade_band(0, 101) == "treated"
    assert timber_grade_band(9000, 9000) == "treated"
    assert grade_band_rank("clean") == 0
    assert grade_band_rank("painted") == 1
    assert grade_band_rank("treated") == 2
    assert grade_band_allowed("clean", "painted") is True
    assert grade_band_allowed("painted", "painted") is True
    assert grade_band_allowed("treated", "painted") is False
    assert grade_band_allowed("treated", "treated") is True
    with pytest.raises(ValidationError):
        grade_band_rank("creosote")


def test_lot_verdict_limits_and_marginal() -> None:
    assert lot_verdict(2000, 100, 3500, 500) == "accepted"
    assert lot_verdict(3500, 500, 3500, 500) == "marginal"
    assert lot_verdict(2800, 100, 3500, 500) == "marginal"
    assert lot_verdict(2000, 400, 3500, 500) == "marginal"
    assert lot_verdict(2799, 399, 3500, 500) == "accepted"
    assert lot_verdict(3501, 100, 3500, 500) == "rejected"
    assert lot_verdict(2000, 501, 3500, 500) == "rejected"


def test_chip_yields_and_balance() -> None:
    assert chip_yield_bp(14000000, 20000000) == 7000
    assert mulch_yield_bp(4000000, 20000000) == 2000
    assert chip_loss_bp(1000000, 1000000, 20000000) == 1000
    assert validate_chip_balance(20000000, 14000000, 4000000, 1000000, 1000000) == 20000000
    with pytest.raises(ValidationError):
        validate_chip_balance(20000000, 14000000, 4000000, 1000000, 999999)
    with pytest.raises(ValidationError):
        chip_yield_bp(20000001, 20000000)
