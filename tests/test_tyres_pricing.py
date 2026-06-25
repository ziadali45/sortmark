"""Tyre pricing rules: mesh, purity, shipment, margin, targets."""

import pytest

from sortmark.tyres import (
    crumb_purity_band_bp,
    crumb_value_cents,
    daily_rate_grams,
    dry_fluff_grams,
    effective_crumb_price_cents_per_kg,
    fluff_value_cents,
    margin_bp,
    margin_cents,
    mesh_band,
    mesh_share_bp,
    price_cents_per_tonne,
    shipment_value_cents,
    steel_purity_band_bp,
    steel_value_cents,
    target_attainment_bp,
    target_shortfall_grams,
    target_standing,
    target_surplus_grams,
    value_per_tonne_cents,
)
from sortmark.validation import ValidationError


def test_mesh_band_edges_belong_to_finer_band() -> None:
    assert mesh_band(0) == "coarse"
    assert mesh_band(19) == "coarse"
    assert mesh_band(20) == "standard"
    assert mesh_band(39) == "standard"
    assert mesh_band(40) == "fine"
    assert mesh_band(79) == "fine"
    assert mesh_band(80) == "powder"
    assert mesh_band(200) == "powder"
    assert mesh_share_bp(10) == 8000
    assert mesh_share_bp(20) == 10000
    assert mesh_share_bp(40) == 11500
    assert mesh_share_bp(80) == 13000


def test_crumb_purity_bands() -> None:
    assert crumb_purity_band_bp(10000) == 10000
    assert crumb_purity_band_bp(9800) == 10000
    assert crumb_purity_band_bp(9799) == 9200
    assert crumb_purity_band_bp(9500) == 9200
    assert crumb_purity_band_bp(9499) == 8500
    assert crumb_purity_band_bp(9200) == 8500
    assert crumb_purity_band_bp(9199) == 7000
    assert crumb_purity_band_bp(0) == 7000


def test_crumb_value_rounds_half_up_once() -> None:
    assert crumb_value_cents(360000, 45, 40, 9600) == 17140
    assert crumb_value_cents(360000, 45, 20, 9900) == 16200
    assert crumb_value_cents(360000, 45, 10, 9600) == 11923
    assert crumb_value_cents(360000, 45, 80, 9900) == 21060
    assert crumb_value_cents(0, 45, 40, 9600) == 0
    assert effective_crumb_price_cents_per_kg(45, 40, 9600) == 48
    assert effective_crumb_price_cents_per_kg(45, 20, 9900) == 45
    assert effective_crumb_price_cents_per_kg(45, 80, 9900) == 59


def test_steel_and_fluff_values() -> None:
    assert steel_purity_band_bp(9500) == 10000
    assert steel_purity_band_bp(9499) == 9000
    assert steel_purity_band_bp(9000) == 9000
    assert steel_purity_band_bp(8999) == 7500
    assert steel_value_cents(90000, 30, 9600) == 2700
    assert steel_value_cents(90000, 30, 9200) == 2430
    assert steel_value_cents(90000, 30, 8000) == 2025
    assert dry_fluff_grams(60000, 1000) == 54000
    assert dry_fluff_grams(60001, 333) == 58003
    assert fluff_value_cents(60000, 8, 1000) == 432
    assert fluff_value_cents(60000, 8, 0) == 480


def test_shipment_value_and_tonne_prices() -> None:
    assert shipment_value_cents(360000, 55) == 19800
    assert shipment_value_cents(1500, 55) == 83
    assert price_cents_per_tonne(55) == 55000
    assert price_cents_per_tonne(0) == 0
    assert value_per_tonne_cents(17140, 360000) == 47611
    assert value_per_tonne_cents(19800, 360000) == 55000


def test_margin_cents_and_bp_sign() -> None:
    assert margin_cents(19800, 17140) == 2660
    assert margin_cents(17140, 19800) == -2660
    assert margin_bp(19800, 17140) == 1343
    assert margin_bp(17140, 19800) == -1552
    assert margin_bp(0, 17140) == 0
    assert margin_bp(19800, 19800) == 0


def test_target_attainment_shortfall_and_standing() -> None:
    assert target_attainment_bp(600000, 500000) == 12000
    assert target_attainment_bp(500000, 500000) == 10000
    assert target_attainment_bp(450000, 500000) == 9000
    assert target_attainment_bp(1, 3) == 3333
    assert target_attainment_bp(0, 500000) == 0
    assert target_shortfall_grams(450000, 500000) == 50000
    assert target_shortfall_grams(600000, 500000) == 0
    assert target_surplus_grams(600000, 500000) == 100000
    assert target_surplus_grams(450000, 500000) == 0
    assert target_standing(500000, 500000) == "met"
    assert target_standing(450000, 500000) == "near"
    assert target_standing(449999, 500000) == "behind"
    assert daily_rate_grams(500000, 31) == 16129
    assert daily_rate_grams(500000, 10) == 50000


def test_pricing_validation_is_exact() -> None:
    with pytest.raises(ValidationError):
        mesh_band(-1)
    with pytest.raises(ValidationError):
        crumb_purity_band_bp(10001)
    with pytest.raises(ValidationError):
        crumb_value_cents(360000, -45, 40, 9600)
    with pytest.raises(ValidationError):
        steel_value_cents(-90000, 30, 9600)
    with pytest.raises(ValidationError):
        dry_fluff_grams(60000, 10001)
    with pytest.raises(ValidationError):
        value_per_tonne_cents(17140, 0)
    with pytest.raises(ValidationError):
        target_attainment_bp(600000, 0)
    with pytest.raises(ValidationError):
        daily_rate_grams(500000, 0)
