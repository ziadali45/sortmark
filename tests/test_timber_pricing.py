"""Timber pricing, biomass energy and target attainment rules."""

import pytest

from sortmark.timber import (
    ash_standing,
    biomass_energy_mj,
    contamination_deduction_cents,
    dry_fibre_rate_bp,
    energy_value_cents,
    gram_value_cents,
    lot_fill_bp,
    lot_headroom_g,
    lot_purchase_cents,
    lot_standing,
    price_mulch_sale,
    price_timber_shipment,
    stock_after_g,
    target_attainment_bp,
    target_standing,
)
from sortmark.validation import ValidationError


def test_gram_value_and_purchase() -> None:
    assert gram_value_cents(10000000, 9000) == 90000
    assert gram_value_cents(1, 9000) == 0
    assert gram_value_cents(500000, 9001) == 4501
    assert lot_purchase_cents(20000000, 2000, 2000, 9000) == 180000
    assert lot_purchase_cents(20000000, 3000, 2000, 9000) == 157500
    assert dry_fibre_rate_bp(16000000, 20000000) == 8000


def test_contamination_deduction_and_cap() -> None:
    assert contamination_deduction_cents(90000, 100, 500) == 0
    assert contamination_deduction_cents(90000, 500, 500) == 0
    assert contamination_deduction_cents(90000, 1500, 500) == 9000
    assert contamination_deduction_cents(90000, 9000, 500) == 45000


def test_price_shipment_exact_components() -> None:
    price = price_timber_shipment(10000000, 2000, 2000, 9000, 100, 500, 5000)
    assert price == {
        "billable_g": 10000000,
        "dry_g": 8000000,
        "gross_cents": 90000,
        "deduction_cents": 0,
        "haul_cents": 5000,
        "net_cents": 85000,
    }
    wet = price_timber_shipment(10000000, 3000, 2000, 9000, 1500, 500, 0)
    assert wet["billable_g"] == 8750000
    assert wet["dry_g"] == 7000000
    assert wet["gross_cents"] == 78750
    assert wet["deduction_cents"] == 7875
    assert wet["net_cents"] == 70875
    with pytest.raises(ValidationError):
        price_timber_shipment(1000000, 2000, 2000, 9000, 0, 500, 9001)


def test_mulch_pricing() -> None:
    price = price_mulch_sale(5000000, 2500, 2000, 16000)
    assert price["billable_g"] == 4687500
    assert price["dry_g"] == 3750000
    assert price["gross_cents"] == 75000
    assert price["net_cents"] == 75000
    dirty = price_mulch_sale(4000000, 2000, 2000, 16000, 1500, 500, 4000)
    assert dirty["gross_cents"] == 64000
    assert dirty["deduction_cents"] == 6400
    assert dirty["net_cents"] == 53600


def test_biomass_energy_value() -> None:
    assert biomass_energy_mj(8000000, 0) == 144000
    assert biomass_energy_mj(8000000, 200) == 141120
    assert biomass_energy_mj(8000000, 10000) == 0
    assert biomass_energy_mj(1000, 0) == 18
    assert energy_value_cents(141120, 600) == 84672
    assert energy_value_cents(144000, 600) == 86400
    assert ash_standing(100) == "clean"
    assert ash_standing(101) == "standard"
    assert ash_standing(300) == "standard"
    assert ash_standing(301) == "dirty"
    assert ash_standing(600) == "dirty"
    assert ash_standing(601) == "reject"


def test_stock_lot_standing() -> None:
    assert lot_headroom_g(500000000, 14000000) == 486000000
    assert lot_fill_bp(500000000, 14000000) == 280
    assert lot_standing(1000, 0) == "empty"
    assert lot_standing(1000, 500) == "filling"
    assert lot_standing(1000, 900) == "near_full"
    assert lot_standing(1000, 1000) == "full"
    assert stock_after_g(14000000, 0, 10000000) == 4000000
    with pytest.raises(ValidationError):
        stock_after_g(1000, 0, 1001)
    with pytest.raises(ValidationError):
        lot_headroom_g(1000, 1001)


def test_target_attainment() -> None:
    assert target_attainment_bp(20000000, 25000000) == 8000
    assert target_attainment_bp(25000000, 25000000) == 10000
    assert target_attainment_bp(30000000, 25000000) == 12000
    assert target_attainment_bp(1, 3) == 3333
    assert target_standing(10000) == "met"
    assert target_standing(12000) == "met"
    assert target_standing(8000) == "on_track"
    assert target_standing(5000) == "behind"
    assert target_standing(4999) == "at_risk"
    with pytest.raises(ValidationError):
        target_attainment_bp(1000, 0)
