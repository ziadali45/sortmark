"""Plastics pricing rules: pellet bands, melt flow, margin."""

import pytest

from sortmark.plastics import (
    effective_pellet_price_cents_per_kg,
    margin_bp,
    margin_cents,
    melt_flow_band,
    pellet_purity_band_bp,
    pellet_value_cents,
    price_cents_per_tonne,
    shipment_value_cents,
    value_per_tonne_cents,
)
from sortmark.validation import ValidationError


def test_pellet_purity_bands() -> None:
    assert pellet_purity_band_bp(10000) == 10000
    assert pellet_purity_band_bp(9800) == 10000
    assert pellet_purity_band_bp(9799) == 9000
    assert pellet_purity_band_bp(9300) == 9000
    assert pellet_purity_band_bp(9299) == 7500
    assert pellet_purity_band_bp(0) == 7500
    with pytest.raises(ValidationError):
        pellet_purity_band_bp(10001)


def test_pellet_value_rounds_half_up_once() -> None:
    assert pellet_value_cents(630, 85, 9500) == 48195
    assert pellet_value_cents(630, 85, 9900) == 53550
    assert pellet_value_cents(333, 85, 9500) == 25475
    assert pellet_value_cents(0, 85, 9500) == 0
    assert effective_pellet_price_cents_per_kg(85, 9500) == 77
    assert effective_pellet_price_cents_per_kg(85, 9900) == 85
    assert effective_pellet_price_cents_per_kg(85, 9000) == 64


def test_melt_flow_bands_belong_to_slower_band() -> None:
    assert melt_flow_band(0) == "extrusion"
    assert melt_flow_band(9) == "extrusion"
    assert melt_flow_band(10) == "moulding"
    assert melt_flow_band(30) == "moulding"
    assert melt_flow_band(31) == "easy_flow"
    assert melt_flow_band(80) == "easy_flow"
    assert melt_flow_band(81) == "high_flow"
    with pytest.raises(ValidationError):
        melt_flow_band(-1)


def test_shipment_value_and_tonne_prices() -> None:
    assert shipment_value_cents(630, 95) == 59850
    assert shipment_value_cents(0, 95) == 0
    assert price_cents_per_tonne(95) == 95000
    assert value_per_tonne_cents(48195, 630) == 76500
    assert value_per_tonne_cents(100, 3) == 33333
    with pytest.raises(ValidationError):
        value_per_tonne_cents(100, 0)


def test_margin_cents_and_bp_sign() -> None:
    assert margin_cents(59850, 48195) == 11655
    assert margin_cents(100, 150) == -50
    assert margin_bp(59850, 48195) == 1947
    assert margin_bp(100, 150) == -5000
    assert margin_bp(100, 100) == 0
    assert margin_bp(0, 100) == 0
    with pytest.raises(ValidationError):
        margin_cents(-1, 100)
