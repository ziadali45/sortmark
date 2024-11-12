"""Pure carbon rules: emissions, offsets, targets, materiality.

No store access lives here. Emissions are integer kilograms of
CO2e, activity quantities milli-units and factors milli-kg per
unit, so every product rounds half up exactly once through the
shared money helpers. Transactional operations live in
:mod:`sortmark.carbon`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    kg_value_cents,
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


def offset_balance_kg(quantity_kg: int, retired_kg: int) -> int:
    """Unretired balance of an offset credit."""
    require_non_negative("quantity_kg", quantity_kg)
    require_non_negative("retired_kg", retired_kg)
    if retired_kg > quantity_kg:
        raise ValidationError("retired_kg cannot exceed quantity_kg")
    return quantity_kg - retired_kg


def retirement_share_bp(quantity_kg: int, retired_kg: int) -> int:
    """Retired share of a credit in basis points, floored."""
    require_positive("quantity_kg", quantity_kg)
    require_non_negative("retired_kg", retired_kg)
    if retired_kg > quantity_kg:
        raise ValidationError("retired_kg cannot exceed quantity_kg")
    return ratio_bp(retired_kg, quantity_kg)


def credit_cost_cents(quantity_kg: int, price_cents_per_tonne: int) -> int:
    """Purchase cost of a credit quantity at a per-tonne price."""
    return kg_value_cents(quantity_kg, price_cents_per_tonne)


def implied_price_cents_per_tonne(total_cost_cents: int, quantity_kg: int) -> int:
    """Per-tonne price implied by a total cost, rounded half up."""
    require_non_negative("total_cost_cents", total_cost_cents)
    require_positive("quantity_kg", quantity_kg)
    return div_half_up(total_cost_cents * MILLI, quantity_kg)


def credit_standing(quantity_kg: int, retired_kg: int) -> str:
    """Credit standing from its balance: held, partial or spent."""
    balance = offset_balance_kg(quantity_kg, retired_kg)
    if retired_kg == 0:
        return "held"
    if balance == 0:
        return "fully_retired"
    return "partially_retired"


def target_kg_from_reduction(base_kg: int, reduction_bp: int) -> int:
    """Target kilograms after cutting ``reduction_bp`` from base.

    The remaining share rounds half up once: a 42 percent cut
    from 1,000,001 kg leaves 580,001 kg, not a floored 580,000.
    """
    require_non_negative("base_kg", base_kg)
    require_non_negative("reduction_bp", reduction_bp)
    if reduction_bp > BP_WHOLE:
        raise ValidationError("reduction_bp must be between 0 and 10000")
    return div_half_up(base_kg * (BP_WHOLE - reduction_bp), BP_WHOLE)


def reduction_achieved_bp(base_kg: int, current_kg: int) -> int:
    """Reduction from base to current in bp; negative if grown.

    Floored toward zero on the magnitude, so a reported cut
    never overstates and a reported rise never understates.
    """
    require_positive("base_kg", base_kg)
    require_non_negative("current_kg", current_kg)
    if current_kg <= base_kg:
        return ratio_bp(base_kg - current_kg, base_kg)
    return -ratio_bp(current_kg - base_kg, base_kg)


def target_progress_bp(base_kg: int, target_kg: int, current_kg: int) -> int:
    """Share of the required reduction already achieved, in bp.

    Uncapped: past the target reports above 10000, and growth
    above base reports negative, so standing is one number.
    """
    require_positive("base_kg", base_kg)
    require_non_negative("target_kg", target_kg)
    require_non_negative("current_kg", current_kg)
    if target_kg >= base_kg:
        raise ValidationError("target_kg must be below base_kg")
    required = base_kg - target_kg
    if current_kg <= base_kg:
        return ratio_bp(base_kg - current_kg, required)
    return -ratio_bp(current_kg - base_kg, required)


def target_standing(base_kg: int, target_kg: int, current_kg: int) -> str:
    """Target standing: met, on_track, behind or grown."""
    progress = target_progress_bp(base_kg, target_kg, current_kg)
    if current_kg <= target_kg:
        return "met"
    if progress < 0:
        return "grown"
    if progress >= 5000:
        return "on_track"
    return "behind"
