"""Finance planning: budgets, accruals, capex, assets, forecasts.

Every figure is exact integer cents. Variance basis points round
half away from zero once through :func:`sortmark.money.div_half_up`;
cost allocation uses largest-remainder apportionment so shares sum
to the allocated total to the cent; straight-line depreciation
floors each month and puts the exact remainder in the final
period, so accumulated depreciation lands precisely on cost minus
residual. Multi-step operations (budget approval, accrual
reversal, capex spend, capitalisation, a depreciation run,
forecast revision) execute in one transaction and move records
only through their declared status transitions, so a refused step
leaves no half-posted finance record behind. Reports live in
:mod:`sortmark.finance_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.validation import require_percent_bp


@dataclass(frozen=True)
class Variance:
    """Planned versus actual for one line or budget, in cents and bp.

    ``variance_cents`` is actual minus planned: positive is an
    overspend. ``variance_bp`` is that variance as basis points of
    the plan, half-up; ``spent_bp`` is actual as basis points of
    the plan, floored so consumption is never overstated.
    """

    planned_cents: int
    actual_cents: int
    variance_cents: int
    variance_bp: int
    spent_bp: int


def budget_variance(planned_cents: int, actual_cents: int) -> Variance:
    """Exact variance of actual against plan; plan must be positive."""
    _require_non_negative("planned_cents", planned_cents)
    _require_non_negative("actual_cents", actual_cents)
    if planned_cents == 0:
        raise ValidationError("planned_cents must be positive to measure variance")
    variance = actual_cents - planned_cents
    return Variance(
        planned_cents=planned_cents,
        actual_cents=actual_cents,
        variance_cents=variance,
        variance_bp=div_half_up(variance * BP_WHOLE, planned_cents),
        spent_bp=actual_cents * BP_WHOLE // planned_cents,
    )


def allocation_shares(total_cents: int, weights_bp: tuple[int, ...]) -> tuple[int, ...]:
    """Apportion ``total_cents`` by basis-point weights, exactly.

    Weights need not sum to 10000; they are normalised by their
    own sum. Each share floors, then the leftover cents go one
    each to the largest fractional remainders, ties broken by
    position, so the shares always sum to ``total_cents`` and a
    zero-weight centre receives exactly zero.
    """
    _require_non_negative("total_cents", total_cents)
    if not weights_bp:
        raise ValidationError("weights_bp must not be empty")
    weights = tuple(
        require_percent_bp(f"weights_bp[{index}]", weight)
        for index, weight in enumerate(weights_bp)
    )
    weight_total = sum(weights)
    if weight_total == 0:
        raise ValidationError("weights_bp must sum to a positive total")
    floors = [total_cents * weight // weight_total for weight in weights]
    remainders = [total_cents * weight % weight_total for weight in weights]
    leftover = total_cents - sum(floors)
    ranked = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in ranked[:leftover]:
        floors[index] += 1
    return tuple(floors)


def forecast_delta_cents(previous_cents: int, new_cents: int) -> int:
    """Signed forecast movement: positive means the outturn grew."""
    _require_non_negative("previous_cents", previous_cents)
    _require_non_negative("new_cents", new_cents)
    return new_cents - previous_cents
