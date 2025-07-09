"""RDF rules: yields, fuel bands, pricing, targets."""

import pytest

from sortmark.errors import ValidationError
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
    test_fee_cents,
    test_verdict,
    yield_verdict,
)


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
