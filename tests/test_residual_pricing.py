"""Residual pricing and diversion arithmetic, exact values."""

import pytest

from sortmark.residual import (
    all_in_rate_cents_per_tonne,
    contamination_excess_bp,
    contamination_surcharge_cents,
    diversion_rate_bp,
    diversion_shortfall_kg,
    landfill_tax_cents,
    price_disposal_load,
    residual_rate_bp,
    tonne_charge_cents,
)
from sortmark.validation import ValidationError


def test_diversion_and_residual_rates_floor() -> None:
    assert diversion_rate_bp(6500, 10000) == 6500
    assert diversion_rate_bp(1, 3) == 3333
    assert diversion_rate_bp(0, 10000) == 0
    assert diversion_rate_bp(0, 0) == 0
    assert diversion_rate_bp(10000, 10000) == 10000
    assert residual_rate_bp(6500, 10000) == 3500
    assert residual_rate_bp(1, 3) == 6667
    assert residual_rate_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        diversion_rate_bp(10001, 10000)
    with pytest.raises(ValidationError):
        diversion_rate_bp(-1, 10000)


def test_tonne_charge_and_tax_round_half_up() -> None:
    assert tonne_charge_cents(12500, 4200) == 52500
    assert tonne_charge_cents(1, 500) == 1
    assert tonne_charge_cents(3, 500) == 2
    assert tonne_charge_cents(1, 499) == 0
    assert tonne_charge_cents(0, 4200) == 0
    assert landfill_tax_cents(12500, 9600) == 120000
    assert landfill_tax_cents(333, 9600) == 3197
    assert all_in_rate_cents_per_tonne(4200, 1800, 9600) == 15600
    assert all_in_rate_cents_per_tonne(0, 0, 0) == 0
    with pytest.raises(ValidationError):
        tonne_charge_cents(1000, -1)


def test_contamination_excess_and_surcharge() -> None:
    assert contamination_excess_bp(1600, 1000) == 600
    assert contamination_excess_bp(1000, 1000) == 0
    assert contamination_excess_bp(400, 1000) == 0
    assert contamination_surcharge_cents(12500, 1600, 1000, 4200) == 3150
    assert contamination_surcharge_cents(12500, 1000, 1000, 4200) == 0
    assert contamination_surcharge_cents(12500, 400, 1000, 4200) == 0
    with pytest.raises(ValidationError):
        contamination_excess_bp(10001, 1000)


def test_contamination_surcharge_is_capped() -> None:
    # Excess 10000 bp caps at 5000 bp of the 40000 cent gate fee.
    assert contamination_surcharge_cents(10000, 10000, 0, 4000) == 20000
    assert contamination_surcharge_cents(10000, 6000, 1000, 4000) == 20000
    assert contamination_surcharge_cents(10000, 5999, 1000, 4000) == 19996


def test_price_disposal_load_components_reconcile() -> None:
    price = price_disposal_load(12500, 1600, 1000, 4200, 1800, 9600)
    assert price == {
        "gate_fee_cents": 52500,
        "haul_cents": 22500,
        "tax_cents": 120000,
        "surcharge_cents": 3150,
        "total_cents": 198150,
    }
    clean = price_disposal_load(10000, 500, 1000, 4200, 1800, 9600)
    assert clean["surcharge_cents"] == 0
    assert clean["total_cents"] == 156000
    with pytest.raises(ValidationError):
        price_disposal_load(0, 0, 1000, 4200, 1800, 9600)


def test_diversion_shortfall_kg() -> None:
    assert diversion_shortfall_kg(100000, 7000, 65000) == 5000
    assert diversion_shortfall_kg(100000, 7000, 70000) == 0
    assert diversion_shortfall_kg(100000, 7000, 80000) == 0
    assert diversion_shortfall_kg(0, 7000, 0) == 0
    # Needed weight 166.5 kg rounds half up to 167 kg.
    assert diversion_shortfall_kg(333, 5000, 100) == 67
    assert diversion_shortfall_kg(333, 5000, 167) == 0
    with pytest.raises(ValidationError):
        diversion_shortfall_kg(100000, 10001, 0)
