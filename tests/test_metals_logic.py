"""Metals rules: split, deduction, pricing, separation, bales."""

import pytest

from sortmark.errors import ValidationError
from sortmark.metals import (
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
)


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
