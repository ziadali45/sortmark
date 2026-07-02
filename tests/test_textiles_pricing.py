"""Textile pricing: reuse bands, rag value, bale purity bands."""

import pytest

from sortmark.textiles import (
    bale_purity_band_bp,
    bale_value_cents,
    effective_price_cents_per_kg,
    garment_batch_value_cents,
    rag_value_cents,
    reuse_price_cents_per_kg,
)
from sortmark.validation import ValidationError


def test_reuse_band_prices() -> None:
    assert reuse_price_cents_per_kg("premium") == 180
    assert reuse_price_cents_per_kg("standard") == 95
    assert reuse_price_cents_per_kg("export") == 45
    assert reuse_price_cents_per_kg("downgrade") == 12
    with pytest.raises(ValidationError):
        reuse_price_cents_per_kg("vintage")


def test_garment_batch_values() -> None:
    assert garment_batch_value_cents(480, "premium") == 86400
    assert garment_batch_value_cents(480, "standard") == 45600
    assert garment_batch_value_cents(480, "export") == 21600
    assert garment_batch_value_cents(480, "downgrade") == 5760
    assert garment_batch_value_cents(0, "premium") == 0
    with pytest.raises(ValidationError):
        garment_batch_value_cents(-1, "premium")


def test_rag_values() -> None:
    assert rag_value_cents(430, 18) == 7740
    assert rag_value_cents(430, 0) == 0
    assert rag_value_cents(0, 18) == 0
    with pytest.raises(ValidationError):
        rag_value_cents(430, -1)


def test_bale_purity_bands() -> None:
    assert bale_purity_band_bp(10000) == 10000
    assert bale_purity_band_bp(9500) == 10000
    assert bale_purity_band_bp(9499) == 9000
    assert bale_purity_band_bp(8500) == 9000
    assert bale_purity_band_bp(8499) == 7500
    assert bale_purity_band_bp(0) == 7500
    with pytest.raises(ValidationError):
        bale_purity_band_bp(10001)


def test_bale_values_round_half_up_once() -> None:
    assert bale_value_cents(400, 41, 9600) == 16400
    assert bale_value_cents(333, 41, 9000) == 12288
    assert bale_value_cents(333, 41, 8000) == 10240
    assert bale_value_cents(1, 41, 9000) == 37
    assert bale_value_cents(0, 41, 9600) == 0
    assert bale_value_cents(400, 0, 9600) == 0


def test_effective_bale_prices() -> None:
    assert effective_price_cents_per_kg(41, 9600) == 41
    assert effective_price_cents_per_kg(41, 9000) == 37
    assert effective_price_cents_per_kg(41, 8000) == 31
    assert effective_price_cents_per_kg(100, 8500) == 90
    assert effective_price_cents_per_kg(100, 8499) == 75
