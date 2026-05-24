"""Glass shipment pricing, feed batch and target arithmetic."""

import pytest

from sortmark.glass import (
    batch_total_kg,
    contamination_deduction_cents,
    lot_purchase_cents,
    price_cullet_shipment,
    recovery_rate_bp,
    recovery_shortfall_kg,
    target_attainment_bp,
    target_needed_kg,
    virgin_displaced_kg,
)
from sortmark.validation import ValidationError


def test_contamination_deduction_excess_and_cap() -> None:
    assert contamination_deduction_cents(100000, 100, 100) == 0
    assert contamination_deduction_cents(100000, 99, 100) == 0
    assert contamination_deduction_cents(100000, 300, 100) == 2000
    assert contamination_deduction_cents(100000, 10000, 0) == 50000
    assert contamination_deduction_cents(333, 1600, 100) == 50
    assert contamination_deduction_cents(0, 10000, 0) == 0


def test_price_shipment_components_reconcile() -> None:
    price = price_cullet_shipment(20000, 4500, 300, 100, haul_cents=5000)
    assert price == {
        "gross_cents": 90000,
        "deduction_cents": 1800,
        "haul_cents": 5000,
        "net_cents": 83200,
    }
    clean = price_cullet_shipment(20000, 4500, 100, 100)
    assert clean["deduction_cents"] == 0
    assert clean["net_cents"] == 90000


def test_price_shipment_rounds_half_up_once() -> None:
    price = price_cullet_shipment(333, 4500, 0, 100)
    assert price["gross_cents"] == 1499
    assert price["net_cents"] == 1499
    exact = price_cullet_shipment(1000, 1000, 0, 0, haul_cents=1000)
    assert exact["net_cents"] == 0
    with pytest.raises(ValidationError):
        price_cullet_shipment(1000, 1000, 0, 0, haul_cents=1001)
    with pytest.raises(ValidationError):
        price_cullet_shipment(0, 4500, 0, 100)


def test_lot_purchase_cents() -> None:
    assert lot_purchase_cents(20000, 1200) == 24000
    assert lot_purchase_cents(333, 1200) == 400
    assert lot_purchase_cents(0, 1200) == 0


def test_feed_batch_virgin_displacement() -> None:
    assert virgin_displaced_kg(10000, 6000) == 6000
    assert virgin_displaced_kg(333, 5000) == 167
    assert virgin_displaced_kg(10000, 10000) == 10000
    assert batch_total_kg(6000, 6000) == 10000
    assert batch_total_kg(333, 3333) == 999
    assert batch_total_kg(10000, 10000) == 10000
    with pytest.raises(ValidationError):
        batch_total_kg(10000, 0)


def test_recovery_rate_and_needed_weight() -> None:
    assert recovery_rate_bp(8000, 10000) == 8000
    assert recovery_rate_bp(1, 3) == 3333
    assert recovery_rate_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        recovery_rate_bp(10001, 10000)
    assert target_needed_kg(10000, 8000) == 8000
    assert target_needed_kg(333, 5000) == 167
    assert target_needed_kg(10000, 0) == 0


def test_target_attainment_and_shortfall() -> None:
    assert target_attainment_bp(8000, 10000, 8000) == 10000
    assert target_attainment_bp(4000, 10000, 8000) == 5000
    assert target_attainment_bp(9000, 10000, 8000) == 11250
    assert target_attainment_bp(8000, 10000, 0) == 0
    assert recovery_shortfall_kg(10000, 8000, 7000) == 1000
    assert recovery_shortfall_kg(10000, 8000, 8000) == 0
    assert recovery_shortfall_kg(10000, 8000, 9000) == 0
