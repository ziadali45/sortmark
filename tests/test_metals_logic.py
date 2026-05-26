"""Metals rules: split, deduction, pricing, separation, bales."""

import pytest

from sortmark.metals import (
    bale_density_kg_per_m3,
    bale_density_verdict,
    bale_expected_kg,
    blend_ferrous_bp,
    deduction_bp,
    ferrous_share_bp,
    ferrous_split_kg,
    grade_eligible,
    grade_price_cents_per_kg,
    lot_value_cents,
    lot_verdict,
    metal_value_cents,
    payable_kg,
    recovery_verdict,
    separation_loss_kg,
    separation_recovery_bp,
    shear_scrap_bp,
    shear_yield_bp,
    target_attainment_bp,
    target_shortfall_kg,
    target_verdict,
)
from sortmark.validation import ValidationError


def test_ferrous_split_rounds_half_up_once() -> None:
    assert ferrous_split_kg(10000, 6200) == (6200, 3800)
    assert ferrous_split_kg(10001, 3333) == (3333, 6668)
    assert ferrous_split_kg(5, 5000) == (3, 2)
    assert ferrous_split_kg(0, 6200) == (0, 0)
    assert ferrous_split_kg(8000, 10000) == (8000, 0)
    assert ferrous_split_kg(8000, 0) == (0, 8000)
    with pytest.raises(ValidationError):
        ferrous_split_kg(-1, 5000)
    with pytest.raises(ValidationError):
        ferrous_split_kg(100, 10001)


def test_deduction_and_payable_kg() -> None:
    assert deduction_bp(400, 250) == 650
    assert deduction_bp(0, 0) == 0
    assert payable_kg(10000, 400, 250) == 9350
    assert payable_kg(10000, 400, 200) == 9400
    assert payable_kg(3333, 1000, 500) == 2833
    assert payable_kg(1, 5000, 0) == 1
    assert payable_kg(10000, 10000, 0) == 0
    with pytest.raises(ValidationError):
        deduction_bp(6000, 5000)


def test_lot_value_deducts_and_rounds_once() -> None:
    assert lot_value_cents(10000, 20, 400, 250) == 187000
    assert lot_value_cents(10000, 20, 400, 200) == 188000
    assert lot_value_cents(1, 1, 5000, 0) == 1
    assert lot_value_cents(0, 620, 0, 0) == 0
    assert lot_value_cents(800, 775, 0, 0) == 620000
    with pytest.raises(ValidationError):
        lot_value_cents(100, -5, 0, 0)


def test_grade_price_by_metal_type_and_band() -> None:
    assert grade_price_cents_per_kg("copper", "wire") == 775
    assert grade_price_cents_per_kg("steel", "heavy_melt") == 20
    assert grade_price_cents_per_kg("aluminium", "ubc") == 131
    assert grade_price_cents_per_kg("aluminium", "extrusion") == 174
    assert grade_price_cents_per_kg("steel", "shredded") == 18
    assert grade_price_cents_per_kg("mixed", "mixed") == 20
    with pytest.raises(ValidationError):
        grade_price_cents_per_kg("titanium", "wire")
    with pytest.raises(ValidationError):
        grade_price_cents_per_kg("copper", "shiny")


def test_metal_value_prices_grade_and_deduction_once() -> None:
    assert metal_value_cents(1000, "copper", "wire", 200, 100) == 751750
    assert metal_value_cents(10000, "steel", "shredded", 0, 0) == 180000
    assert metal_value_cents(500, "aluminium", "extrusion", 1000, 0) == 78300
    assert metal_value_cents(2000, "brass", "mixed", 500, 500) == 547200
    with pytest.raises(ValidationError):
        metal_value_cents(100, "copper", "wire", 9000, 2000)


def test_lot_verdict_boundaries() -> None:
    assert lot_verdict(400, 200) == "accept"
    assert lot_verdict(1500, 300) == "accept"
    assert lot_verdict(1501, 0) == "quarantine"
    assert lot_verdict(0, 301) == "quarantine"
    assert lot_verdict(0, 800) == "quarantine"
    assert lot_verdict(0, 801) == "reject"
    assert lot_verdict(9000, 900) == "reject"


def test_grade_eligible_caps_are_inclusive() -> None:
    assert grade_eligible(500, 200, 500, 200) is True
    assert grade_eligible(501, 200, 500, 200) is False
    assert grade_eligible(500, 201, 500, 200) is False
    assert grade_eligible(0, 0, 0, 0) is True


def test_blend_ferrous_bp_weights_by_weight() -> None:
    assert blend_ferrous_bp(((10000, 6000), (5000, 3000))) == 5000
    assert blend_ferrous_bp(((3333, 3333), (6667, 6667))) == 5556
    assert blend_ferrous_bp(((8000, 6200),)) == 6200
    with pytest.raises(ValidationError):
        blend_ferrous_bp(())
    with pytest.raises(ValidationError):
        blend_ferrous_bp(((0, 5000),))


def test_ferrous_share_bp_floors() -> None:
    assert ferrous_share_bp(5700, 9500) == 6000
    assert ferrous_share_bp(1, 3) == 3333
    assert ferrous_share_bp(0, 0) == 0
    assert ferrous_share_bp(6200, 10000) == 6200


def test_separation_recovery_and_loss() -> None:
    assert separation_recovery_bp(5700, 6200) == 9193
    assert separation_recovery_bp(3200, 3800) == 8421
    assert separation_recovery_bp(0, 0) == 0
    assert separation_loss_kg(10000, 5700, 3800, 300) == 200
    assert separation_loss_kg(3800, 3200, 400, 100) == 100
    assert separation_loss_kg(10000, 10000) == 0
    with pytest.raises(ValidationError):
        separation_loss_kg(1000, 600, 500)


def test_recovery_verdict_bands() -> None:
    assert recovery_verdict(10000) == "excellent"
    assert recovery_verdict(9000) == "excellent"
    assert recovery_verdict(8999) == "good"
    assert recovery_verdict(7500) == "good"
    assert recovery_verdict(7499) == "fair"
    assert recovery_verdict(5000) == "fair"
    assert recovery_verdict(4999) == "poor"
    assert recovery_verdict(0) == "poor"


def test_shear_yield_and_scrap_shares() -> None:
    assert shear_yield_bp(8500, 10000) == 8500
    assert shear_scrap_bp(1200, 10000) == 1200
    assert shear_yield_bp(1, 3) == 3333
    assert shear_yield_bp(0, 0) == 0
    assert shear_scrap_bp(0, 10000) == 0


def test_bale_density_from_dimensions() -> None:
    assert bale_density_kg_per_m3(800, 1200, 800, 800) == 1042
    assert bale_density_kg_per_m3(400, 1200, 800, 800) == 521
    assert bale_density_kg_per_m3(300, 1200, 800, 800) == 391
    assert bale_density_kg_per_m3(200, 1200, 800, 800) == 260
    assert bale_density_kg_per_m3(1000, 1000, 1000, 1000) == 1000
    with pytest.raises(ValidationError):
        bale_density_kg_per_m3(800, 0, 800, 800)
    with pytest.raises(ValidationError):
        bale_density_kg_per_m3(0, 1200, 800, 800)


def test_bale_density_verdict_and_expected_kg() -> None:
    assert bale_density_verdict(299) == "reject"
    assert bale_density_verdict(300) == "light"
    assert bale_density_verdict(499) == "light"
    assert bale_density_verdict(500) == "standard"
    assert bale_density_verdict(1000) == "standard"
    assert bale_density_verdict(1001) == "dense"
    assert bale_expected_kg(500, 1200, 800, 800) == 384
    assert bale_expected_kg(1042, 1200, 800, 800) == 800
    assert bale_expected_kg(0, 1200, 800, 800) == 0


def test_target_attainment_shortfall_and_verdict() -> None:
    assert target_attainment_bp(8500, 10000) == 8500
    assert target_attainment_bp(12000, 10000) == 12000
    assert target_attainment_bp(1, 3) == 3333
    assert target_attainment_bp(0, 0) == 0
    assert target_shortfall_kg(8500, 10000) == 1500
    assert target_shortfall_kg(12000, 10000) == 0
    assert target_verdict(10000, 10000) == "met"
    assert target_verdict(9999, 10000) == "missed"
    with pytest.raises(ValidationError):
        target_verdict(0, 0)
