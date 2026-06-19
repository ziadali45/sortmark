"""RDF rules: yields, fuel bands, pricing, targets."""

import pytest

from sortmark.rdf import (
    aggregate_grade,
    aggregate_price_cents_per_kg,
    aggregate_value_cents,
    bale_density_kg_per_m3,
    bale_factor_bp,
    bale_price_cents_per_kg,
    bale_value_at_grade_cents,
    bale_value_cents,
    batch_loss_grams,
    blend_calorific_kj,
    blend_yield_bp,
    calorific_band,
    chlorine_deduction_bp,
    density_adjustment_bp,
    dry_grams,
    expected_rdf_grams,
    feedstock_value_cents,
    feedstock_verdict,
    fines_disposal_at_rate_cents,
    fines_disposal_cents,
    fines_disposal_rate_cents_per_kg,
    grams_per_bale,
    moisture_deduction_bp,
    rdf_yield_bp,
    shipment_handling_cents,
    shipment_net_cents,
    shipment_value_per_kg_cents,
    target_attainment_bp,
    target_bonus_cents,
    target_remaining_grams,
    target_verdict,
    yield_verdict,
)
from sortmark.rdf import test_fee_cents as fee_cents_for
from sortmark.rdf import test_verdict as verdict_for
from sortmark.validation import ValidationError


def test_expected_rdf_and_gate_value() -> None:
    assert expected_rdf_grams(2_000_000, "plastic_reject") == 1_520_000
    assert expected_rdf_grams(1_000_000, "mixed_msw") == 420_000
    assert feedstock_value_cents(2_000_000, "plastic_reject") == 72960
    assert feedstock_value_cents(0, "mixed") == 0
    with pytest.raises(ValidationError):
        expected_rdf_grams(1000, "glass")
    with pytest.raises(ValidationError):
        feedstock_value_cents(-1, "mixed")


def test_feedstock_verdict_bands() -> None:
    assert feedstock_verdict(50, 2000, 1000) == "accept"
    assert feedstock_verdict(100, 4000, 3500) == "accept"
    assert feedstock_verdict(101, 2000, 1000) == "quarantine"
    assert feedstock_verdict(50, 4001, 1000) == "quarantine"
    assert feedstock_verdict(50, 2000, 3501) == "quarantine"
    assert feedstock_verdict(201, 2000, 1000) == "reject"
    with pytest.raises(ValidationError):
        feedstock_verdict(10001, 0, 0)


def test_dry_grams_and_yield() -> None:
    assert dry_grams(2_000_000, 2000) == 1_600_000
    assert dry_grams(1001, 5000) == 501
    assert rdf_yield_bp(760_000, 1_000_000) == 7600
    assert rdf_yield_bp(0, 0) == 0
    assert yield_verdict(8100, "plastic_reject") == "excellent"
    assert yield_verdict(7600, "plastic_reject") == "on_target"
    assert yield_verdict(7099, "plastic_reject") == "short"


def test_batch_loss() -> None:
    assert batch_loss_grams(1000, 500, 200, 100, 100) == 100
    assert batch_loss_grams(1000) == 1000
    with pytest.raises(ValidationError):
        batch_loss_grams(1000, 600, 500)


def test_calorific_bands_and_deductions() -> None:
    assert calorific_band(18000) == "premium"
    assert calorific_band(17999) == "standard"
    assert calorific_band(14000) == "standard"
    assert calorific_band(10000) == "low"
    assert calorific_band(9999) == "substandard"
    assert chlorine_deduction_bp(50) == 0
    assert chlorine_deduction_bp(100) == 500
    assert chlorine_deduction_bp(150) == 1200
    assert chlorine_deduction_bp(151) == 2500
    assert moisture_deduction_bp(1500) == 0
    assert moisture_deduction_bp(2500) == 600
    assert moisture_deduction_bp(3500) == 1400
    assert moisture_deduction_bp(3501) == 2400


def test_density_bands() -> None:
    assert bale_density_kg_per_m3(1_000_000, 1800) == 556
    assert bale_density_kg_per_m3(450_000, 1000) == 450
    assert density_adjustment_bp(550) == 800
    assert density_adjustment_bp(350) == 0
    assert density_adjustment_bp(349) == -1000
    with pytest.raises(ValidationError):
        bale_density_kg_per_m3(1000, 0)


def test_bale_pricing_exact() -> None:
    assert bale_price_cents_per_kg("premium") == 52
    assert bale_price_cents_per_kg("low") == 22
    assert bale_factor_bp(19000, 40, 1000, 556) == 12300
    assert bale_value_cents(1_000_000, 38, 19000, 40, 1000, 1800) == 46740
    assert bale_value_at_grade_cents(500_000, "standard", 15000, 80, 2000, 1250) == 16910
    assert bale_value_cents(1_000_000, 38, 16000, 40, 1000, 0) == 38000
    with pytest.raises(ValidationError):
        bale_price_cents_per_kg("gold")


def test_aggregate_pricing_and_grade() -> None:
    assert aggregate_price_cents_per_kg("glass_sand") == 13
    assert aggregate_value_cents(2_000_000, 9, "fine", 400, 100) == 19602
    assert aggregate_value_cents(1_000_000, 5, "oversize", 2000, 500) == 2975
    assert aggregate_grade(400, 100) == "construction"
    assert aggregate_grade(1000, 500) == "sub_base"
    assert aggregate_grade(400, 2000) == "fill"
    assert aggregate_grade(3000, 100) == "fill"
    with pytest.raises(ValidationError):
        aggregate_value_cents(1000, 5, "medium", 9000, 9000)


def test_fines_disposal() -> None:
    assert fines_disposal_rate_cents_per_kg(4000) == 14
    assert fines_disposal_rate_cents_per_kg(2000) == 9
    assert fines_disposal_rate_cents_per_kg(1000) == 5
    assert fines_disposal_cents(800_000, 4000, 3500) == 13440
    assert fines_disposal_cents(800_000, 1000, 2000) == 4000
    assert fines_disposal_at_rate_cents(800_000, 20) == 16000


def test_calorific_test_rules() -> None:
    assert fee_cents_for("bomb") == 8500
    assert fee_cents_for("ultimate") == 14900
    assert verdict_for(16000, 80, 2000, 1500) == "pass"
    assert verdict_for(12000, 80, 2000, 1500) == "conditional"
    assert verdict_for(16000, 120, 2000, 1500) == "conditional"
    assert verdict_for(9000, 80, 2000, 1500) == "fail"
    assert verdict_for(16000, 200, 2000, 1500) == "fail"
    with pytest.raises(ValidationError):
        fee_cents_for("guess")


def test_shipment_rules() -> None:
    assert shipment_handling_cents(500_000, 250) == 12500
    assert shipment_net_cents(500_000, 80_000, 250) == 407500
    assert shipment_net_cents(10_000, 20_000, 0) == -10000
    assert shipment_value_per_kg_cents(500_000, 20_000_000) == 25
    assert grams_per_bale(20_000_000, 40) == 500_000
    with pytest.raises(ValidationError):
        grams_per_bale(1000, 0)


def test_target_rules() -> None:
    assert target_attainment_bp(1_100_000, 1_000_000) == 11000
    assert target_attainment_bp(900_000, 1_000_000) == 9000
    assert target_verdict(10000) == "met"
    assert target_verdict(9000) == "near"
    assert target_verdict(8999) == "behind"
    assert target_remaining_grams(900_000, 1_000_000) == 100_000
    assert target_remaining_grams(1_100_000, 1_000_000) == 0
    assert target_bonus_cents(1_100_000, 1_000_000, 6) == 600
    assert target_bonus_cents(900_000, 1_000_000, 6) == 0
    with pytest.raises(ValidationError):
        target_attainment_bp(1000, 0)


def test_blends() -> None:
    assert blend_calorific_kj(((1000, 18000), (3000, 14000))) == 15000
    assert blend_yield_bp(((1000, "plastic_reject"), (1000, "mixed_msw"))) == 5900
    with pytest.raises(ValidationError):
        blend_calorific_kj(())
    with pytest.raises(ValidationError):
        blend_yield_bp(())
