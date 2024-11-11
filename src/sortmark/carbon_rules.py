"""Pure carbon rules: emissions, offsets, targets, materiality.

No store access lives here. Emissions are integer kilograms of
CO2e, activity quantities milli-units and factors milli-kg per
unit, so every product rounds half up exactly once through the
shared money helpers. Transactional operations live in
:mod:`sortmark.carbon`.
"""

from __future__ import annotations

from sortmark.money import (
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
    share_bp,
)
from sortmark.validation import require_date

SCOPES = ("scope1", "scope2", "scope3")
MILLI = 1000


def emissions_kg(quantity_milliunits: int, factor_milli_kg_per_unit: int) -> int:
    """Kilograms of CO2e from an activity quantity and its factor.

    Both inputs are milli-scaled, so the divisor is a million:
    12,500 litres of diesel (12,500,000 milli-litres) at
    2,680 milli-kg per litre is 33,500 kg exactly. Rounding is
    half up, once, at the activity line.
    """
    require_non_negative("quantity_milliunits", quantity_milliunits)
    require_non_negative("factor_milli_kg_per_unit", factor_milli_kg_per_unit)
    return div_half_up(quantity_milliunits * factor_milli_kg_per_unit, MILLI * MILLI)


def scope_total_kg(scope1_kg: int, scope2_kg: int, scope3_kg: int) -> int:
    """Gross inventory total across the three scopes."""
    require_non_negative("scope1_kg", scope1_kg)
    require_non_negative("scope2_kg", scope2_kg)
    require_non_negative("scope3_kg", scope3_kg)
    return scope1_kg + scope2_kg + scope3_kg


def scope_share_bp(scope_kg: int, total_kg: int) -> int:
    """One scope as a floored basis-point share of the gross total."""
    require_non_negative("scope_kg", scope_kg)
    require_non_negative("total_kg", total_kg)
    return share_bp(scope_kg, total_kg)


def net_emissions_kg(gross_kg: int, retired_kg: int) -> int:
    """Gross emissions less retired offsets; may go negative.

    A plant that retires more than it emitted reports a negative
    net rather than a clamped zero, so over-retirement is visible
    in the account instead of hidden by it.
    """
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("retired_kg", retired_kg)
    return gross_kg - retired_kg


def offset_coverage_bp(gross_kg: int, retired_kg: int) -> int:
    """Share of gross emissions covered by retirements, in bp."""
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("retired_kg", retired_kg)
    return ratio_bp(retired_kg, gross_kg)


def annualised_kg(period_kg: int, period_days: int) -> int:
    """A period total scaled to a 365-day year, rounded half up."""
    require_non_negative("period_kg", period_kg)
    require_positive("period_days", period_days)
    return div_half_up(period_kg * 365, period_days)


def intensity_kg_per_tonne(total_kg: int, output_kg: int) -> int:
    """Kilograms of CO2e per tonne of output, rounded half up."""
    require_non_negative("total_kg", total_kg)
    require_positive("output_kg", output_kg)
    return div_half_up(total_kg * MILLI, output_kg)


def factor_valid_on(valid_from: str, valid_to: str, on_date: str) -> bool:
    """Whether a factor's validity window covers a date.

    An empty ``valid_to`` is open-ended. Both bounds are
    inclusive: a factor valid to 31 December still prices
    activity on that day.
    """
    require_date("valid_from", valid_from)
    require_date("on_date", on_date)
    if on_date < valid_from:
        return False
    if valid_to:
        require_date("valid_to", valid_to)
        return on_date <= valid_to
    return True
