"""Energy and utilities: readings, tariffs, bills, allocations.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`, rounded half-up once where a division
produces cents. Consumption is integer kWh derived from register
deltas with rollover handling; tariff unit prices are integer
milli-cents per kWh so band pricing never loses a fraction of a
cent before the single final rounding; allocation shares use the
largest-remainder method so allocated cents and kWh sum exactly
to the bill. Multi-step operations run in one transaction and
move records only through their declared status transitions, so
a refused step leaves no half-allocated bill or half-retired
certificate behind. Reports live in
:mod:`sortmark.energy_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.validation import days_between, require_date


def _require_positive(name: str, value: int) -> int:
    _require_non_negative(name, value)
    if value == 0:
        raise ValidationError(f"{name} must be positive")
    return value


def consumption_delta_kwh(
    previous_register_kwh: int,
    register_kwh: int,
    *,
    rollover_modulus_kwh: int = 0,
    multiplier: int = 1,
) -> int:
    """kWh between two register values, handling register rollover.

    With a modulus (a five-dial register wraps at 100000) a
    falling register is a wrap: consumption is the distance to
    the modulus plus the new value. Without one, a falling
    register is an error rather than negative consumption.
    Register values must lie below the modulus when one is set.
    The multiplier (current-transformer ratio) scales the delta.
    """
    _require_non_negative("previous_register_kwh", previous_register_kwh)
    _require_non_negative("register_kwh", register_kwh)
    _require_non_negative("rollover_modulus_kwh", rollover_modulus_kwh)
    _require_positive("multiplier", multiplier)
    if rollover_modulus_kwh:
        for name, value in (
            ("previous_register_kwh", previous_register_kwh),
            ("register_kwh", register_kwh),
        ):
            if value >= rollover_modulus_kwh:
                raise ValidationError(f"{name} must be below the rollover modulus")
    if register_kwh >= previous_register_kwh:
        delta = register_kwh - previous_register_kwh
    elif rollover_modulus_kwh:
        delta = rollover_modulus_kwh - previous_register_kwh + register_kwh
    else:
        raise ValidationError("register fell with no rollover modulus set")
    return delta * multiplier


def period_days(period_start: str, period_end: str) -> int:
    """Inclusive days in a billing period; end must not precede start."""
    require_date("period_start", period_start)
    require_date("period_end", period_end)
    days = days_between("period_start", period_start, "period_end", period_end) + 1
    if days < 1:
        raise ValidationError("period_end must not be before period_start")
    return days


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

    The first ``band1_limit_kwh`` price at band 1, the rest at
    band 2; a zero limit prices everything at band 2. Milli-cent
    products are summed first and rounded half-up once, so the
    total reproduces from the inputs with no per-band rounding.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("band1_limit_kwh", band1_limit_kwh)
    _require_non_negative("band1_millicents_per_kwh", band1_millicents_per_kwh)
    _require_non_negative("band2_millicents_per_kwh", band2_millicents_per_kwh)
    band1_kwh = min(kwh, band1_limit_kwh)
    band2_kwh = kwh - band1_kwh
    millicents = (
        band1_kwh * band1_millicents_per_kwh + band2_kwh * band2_millicents_per_kwh
    )
    return BandCharge(
        band1_kwh=band1_kwh,
        band2_kwh=band2_kwh,
        energy_cents=div_half_up(millicents, 1000),
    )


def standing_charge_cents(days: int, cents_per_day: int) -> int:
    """Standing charge for ``days`` at a daily rate, exact cents."""
    _require_non_negative("days", days)
    _require_non_negative("cents_per_day", cents_per_day)
    return days * cents_per_day


def load_factor_bp(kwh: int, *, peak_kw: int, hours: int) -> int:
    """Average demand as basis points of peak demand, floored.

    ``kwh`` over ``hours`` against a ``peak_kw`` ceiling: a flat
    load scores 10000, a spiky sorting line far less. Zero peak
    or hours report zero rather than dividing.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("hours", hours)
    return ratio_bp(kwh, peak_kw * hours)
