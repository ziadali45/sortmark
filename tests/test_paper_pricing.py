"""Paper shipment pricing by grade price and moisture."""

import pytest

from sortmark.paper import (
    bale_purchase_cents,
    gram_value_cents,
    price_paper_shipment,
    prohibitives_deduction_cents,
    reject_disposal_cents,
)
from sortmark.validation import ValidationError


def test_gram_value_rounds_half_up_once() -> None:
    assert gram_value_cents(20000000, 12000) == 240000
    assert gram_value_cents(500000, 12000) == 6000
    assert gram_value_cents(1500000, 1) == 2
    assert gram_value_cents(499999, 1) == 0
    assert gram_value_cents(0, 12000) == 0
    with pytest.raises(ValidationError):
        gram_value_cents(-1, 12000)


def test_shipment_at_target_moisture_prices_net_weight() -> None:
    price = price_paper_shipment(10000000, 1000, 1000, 12000, 50, 100, 0)
    assert price == {
        "billable_g": 10000000,
        "dry_g": 9000000,
        "gross_cents": 120000,
        "deduction_cents": 0,
        "haul_cents": 0,
        "net_cents": 120000,
    }


def test_wet_shipment_is_paid_for_dry_fibre_not_water() -> None:
    price = price_paper_shipment(20000000, 1200, 1000, 12000, 200, 100, 5000)
    assert price["billable_g"] == 19555556
    assert price["dry_g"] == 17600000
    assert price["gross_cents"] == 234667
    assert price["deduction_cents"] == 2347
    assert price["haul_cents"] == 5000
    assert price["net_cents"] == 227320


def test_dry_shipment_is_credited_up_to_target() -> None:
    price = price_paper_shipment(10000000, 500, 1000, 12000)
    assert price["billable_g"] == 10555556
    assert price["dry_g"] == 9500000
    assert price["gross_cents"] == 126667
    assert price["net_cents"] == 126667


def test_prohibitives_deduction_allowance_and_cap() -> None:
    assert prohibitives_deduction_cents(120000, 100, 100) == 0
    assert prohibitives_deduction_cents(120000, 50, 100) == 0
    assert prohibitives_deduction_cents(120000, 200, 100) == 1200
    assert prohibitives_deduction_cents(120000, 10000, 0) == 60000
    assert prohibitives_deduction_cents(120000, 6000, 0) == 60000


def test_haul_beyond_value_refused() -> None:
    with pytest.raises(ValidationError):
        price_paper_shipment(10000000, 1000, 1000, 12000, 0, 0, 120001)
    price = price_paper_shipment(10000000, 1000, 1000, 12000, 0, 0, 120000)
    assert price["net_cents"] == 0
    with pytest.raises(ValidationError):
        price_paper_shipment(0, 1000, 1000, 12000)


def test_bale_purchase_and_reject_disposal() -> None:
    assert bale_purchase_cents(20000000, 1000, 1000, 12000) == 240000
    assert bale_purchase_cents(20000000, 1200, 1000, 12000) == 234667
    assert bale_purchase_cents(20000000, 500, 1000, 12000) == 253333
    assert reject_disposal_cents(2000000, 8000) == 16000
    assert reject_disposal_cents(0, 8000) == 0
