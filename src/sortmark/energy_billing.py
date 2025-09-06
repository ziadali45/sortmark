"""Energy billing rules: band, standing and demand charges."""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative


@dataclass(frozen=True)
class BandCharge:
    """Two-band tariff pricing for one quantity of kWh."""

    band1_kwh: int
    band2_kwh: int
    energy_cents: int


def band_charge_cents(
    kwh: int,
    *,
    band1_limit_kwh: int,
    band1_millicents_per_kwh: int,
    band2_millicents_per_kwh: int,
) -> BandCharge:
    """Price ``kwh`` across two bands, exact to the cent.

    Milli-cent products are summed and rounded half-up once.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("band1_limit_kwh", band1_limit_kwh)
    _require_non_negative("band1_millicents_per_kwh", band1_millicents_per_kwh)
    _require_non_negative("band2_millicents_per_kwh", band2_millicents_per_kwh)
    band1_kwh = min(kwh, band1_limit_kwh)
    band2_kwh = kwh - band1_kwh
    millicents = band1_kwh * band1_millicents_per_kwh
    millicents += band2_kwh * band2_millicents_per_kwh
    cents = div_half_up(millicents, 1000)
    return BandCharge(band1_kwh=band1_kwh, band2_kwh=band2_kwh, energy_cents=cents)


def standing_charge_cents(days: int, cents_per_day: int) -> int:
    """Standing charge for ``days`` at a daily rate, exact cents."""
    _require_non_negative("days", days)
    _require_non_negative("cents_per_day", cents_per_day)
    return days * cents_per_day


def load_factor_bp(kwh: int, *, peak_kw: int, hours: int) -> int:
    """Average demand as floored bp of peak; zero peak/hours is 0."""
    _require_non_negative("kwh", kwh)
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("hours", hours)
    return ratio_bp(kwh, peak_kw * hours)


def demand_charge_cents(
    peak_kw: int,
    *,
    contracted_kw: int,
    demand_cents_per_kw: int,
    excess_demand_bp: int = 15000,
) -> tuple[int, int]:
    """Peak demand charge and excess kW: contracted kW at the
    rate, excess at ``excess_demand_bp`` of it, half-up once."""
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("contracted_kw", contracted_kw)
    _require_non_negative("demand_cents_per_kw", demand_cents_per_kw)
    _require_non_negative("excess_demand_bp", excess_demand_bp)
    excess_kw = max(0, peak_kw - contracted_kw)
    contracted_charge = min(peak_kw, contracted_kw) * demand_cents_per_kw
    excess_milli = excess_kw * demand_cents_per_kw * excess_demand_bp
    excess_charge = div_half_up(excess_milli, 10_000)
    return contracted_charge + excess_charge, excess_kw


@dataclass(frozen=True)
class ExpectedBill:
    """What a bill should cost, itemised in exact cents."""

    energy_cents: int
    standing_cents: int
    demand_cents: int
    tax_cents: int
    total_cents: int
    excess_kw: int


def expected_bill_cents(
    *,
    kwh: int,
    days: int,
    peak_kw: int,
    contracted_kw: int,
    band1_limit_kwh: int,
    band1_millicents_per_kwh: int,
    band2_millicents_per_kwh: int,
    standing_charge_cents_per_day: int,
    demand_cents_per_kw: int,
    excess_demand_bp: int,
    tax_bp: int,
) -> ExpectedBill:
    """Expected bill: bands + standing + demand, then tax half-up."""
    if isinstance(tax_bp, bool) or not isinstance(tax_bp, int) or not 0 <= tax_bp <= 10_000:
        raise ValidationError("tax_bp must be between 0 and 10000")
    bands = band_charge_cents(
        kwh,
        band1_limit_kwh=band1_limit_kwh,
        band1_millicents_per_kwh=band1_millicents_per_kwh,
        band2_millicents_per_kwh=band2_millicents_per_kwh,
    )
    standing = standing_charge_cents(days, standing_charge_cents_per_day)
    demand, excess_kw = demand_charge_cents(
        peak_kw,
        contracted_kw=contracted_kw,
        demand_cents_per_kw=demand_cents_per_kw,
        excess_demand_bp=excess_demand_bp,
    )
    pre_tax = bands.energy_cents + standing + demand
    tax = div_half_up(pre_tax * tax_bp, 10_000)
    return ExpectedBill(
        energy_cents=bands.energy_cents,
        standing_cents=standing,
        demand_cents=demand,
        tax_cents=tax,
        total_cents=pre_tax + tax,
        excess_kw=excess_kw,
    )


def bill_variance(billed_cents: int, expected_cents: int) -> tuple[int, int]:
    """Signed variance cents and bp of expected, half away from
    zero; zero expected with a bill reports 10000 bp."""
    _require_non_negative("billed_cents", billed_cents)
    _require_non_negative("expected_cents", expected_cents)
    variance_cents = billed_cents - expected_cents
    if expected_cents == 0:
        return variance_cents, 10_000 if billed_cents else 0
    return variance_cents, div_half_up(variance_cents * 10_000, expected_cents)
