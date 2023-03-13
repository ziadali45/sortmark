import pytest

from sortmark.errors import ValidationError
from sortmark.logistics import (
    carrier_blockers,
    cost_per_tonne_cents,
    haulage_base_cents,
    quote_haulage,
    utilisation_bp,
)


def test_haulage_base_exact_values() -> None:
    # 24 tonnes x 640 km x 12 cents per tonne-km.
    assert haulage_base_cents(24000, 640, 12) == 184320
    # 1 kg x 1 km x 500 cents = 0.5 cents, half-up to 1.
    assert haulage_base_cents(1, 1, 500) == 1
    # 333 kg x 10 km x 7 cents = 23.31 cents, rounds to 23.
    assert haulage_base_cents(333, 10, 7) == 23
    assert haulage_base_cents(0, 640, 12) == 0
    assert haulage_base_cents(24000, 0, 12) == 0
    with pytest.raises(ValidationError):
        haulage_base_cents(-1, 640, 12)
    with pytest.raises(ValidationError):
        haulage_base_cents(24000, -5, 12)
    with pytest.raises(ValidationError):
        haulage_base_cents(24000, 640, -12)


def test_quote_haulage_surcharge_and_minimum() -> None:
    quote = quote_haulage(
        24000,
        640,
        rate_cents_per_tonne_km=12,
        min_charge_cents=45000,
        fuel_surcharge_bp=850,
    )
    assert quote.base_cents == 184320
    # 8.50% of 184320 = 15667.2, half-up to 15667.
    assert quote.surcharge_cents == 15667
    assert quote.total_cents == 199987
    assert quote.min_charge_applied is False
    small = quote_haulage(
        1000,
        50,
        rate_cents_per_tonne_km=12,
        min_charge_cents=45000,
        fuel_surcharge_bp=1000,
    )
    # Weight-distance is 600 cents, so the minimum floors the base.
    assert small.base_cents == 45000
    assert small.surcharge_cents == 4500
    assert small.total_cents == 49500
    assert small.min_charge_applied is True
    free = quote_haulage(24000, 640, rate_cents_per_tonne_km=0)
    assert free.total_cents == 0
    with pytest.raises(ValidationError):
        quote_haulage(1000, 50, rate_cents_per_tonne_km=12, fuel_surcharge_bp=10001)
    with pytest.raises(ValidationError):
        quote_haulage(1000, 50, rate_cents_per_tonne_km=12, min_charge_cents=-1)


def test_cost_per_tonne_and_utilisation_exact() -> None:
    # 199987 cents over 24 tonnes = 8332.79..., half-up 8333.
    assert cost_per_tonne_cents(199987, 24000) == 8333
    assert cost_per_tonne_cents(100000, 1000) == 100000
    assert cost_per_tonne_cents(1, 3000) == 0
    assert cost_per_tonne_cents(3, 2000) == 2
    with pytest.raises(ValidationError):
        cost_per_tonne_cents(1000, 0)
    with pytest.raises(ValidationError):
        cost_per_tonne_cents(-5, 1000)
    assert utilisation_bp(24000, 28000) == 8571
    assert utilisation_bp(28000, 28000) == 10000
    assert utilisation_bp(1, 3) == 3333
    assert utilisation_bp(100, 0) == 0
    with pytest.raises(ValidationError):
        utilisation_bp(-1, 28000)


def test_carrier_blockers_cover_status_and_dates() -> None:
    carrier: dict[str, object] = {
        "code": "CAR1",
        "status": "active",
        "licence_expires_on": "2027-06-30",
        "insurance_expires_on": "2027-03-31",
    }
    assert carrier_blockers(carrier, "2026-12-28") == ()
    assert carrier_blockers(carrier, "2027-03-31") == ()
    expired = carrier_blockers(carrier, "2027-04-01")
    assert expired == ("carrier CAR1 insurance expired 2027-03-31",)
    both = carrier_blockers(carrier, "2027-07-01")
    assert len(both) == 2
    suspended = {**carrier, "status": "suspended"}
    assert carrier_blockers(suspended, "2026-12-28") == ("carrier CAR1 is suspended",)
    undeclared = {**carrier, "licence_expires_on": "", "insurance_expires_on": ""}
    blockers = carrier_blockers(undeclared, "2026-12-28")
    assert blockers == (
        "carrier CAR1 has no licence expiry declared",
        "carrier CAR1 has no insurance expiry declared",
    )
    with pytest.raises(ValidationError):
        carrier_blockers(carrier, "28-12-2026")
