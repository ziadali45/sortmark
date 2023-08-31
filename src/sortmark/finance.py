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


def depreciable_cents(cost_cents: int, residual_cents: int) -> int:
    """Cost less residual: the exact sum depreciation must reach."""
    _require_non_negative("cost_cents", cost_cents)
    _require_non_negative("residual_cents", residual_cents)
    if residual_cents > cost_cents:
        raise ValidationError("residual_cents cannot exceed cost_cents")
    return cost_cents - residual_cents


def straight_line_schedule(
    cost_cents: int, residual_cents: int, useful_life_months: int
) -> tuple[int, ...]:
    """Monthly straight-line charges summing to cost minus residual.

    Every month floors to ``depreciable // life`` and the final
    month carries the exact remainder, so no cent is lost or
    invented over the asset's life.
    """
    if isinstance(useful_life_months, bool) or not isinstance(useful_life_months, int):
        raise ValidationError("useful_life_months must be an integer")
    if useful_life_months < 1:
        raise ValidationError("useful_life_months must be at least 1")
    depreciable = depreciable_cents(cost_cents, residual_cents)
    monthly = depreciable // useful_life_months
    schedule = [monthly] * useful_life_months
    schedule[-1] += depreciable - monthly * useful_life_months
    return tuple(schedule)


def depreciation_for_months(
    cost_cents: int,
    residual_cents: int,
    useful_life_months: int,
    *,
    months_elapsed: int,
    months: int,
) -> int:
    """Charge for ``months`` starting after ``months_elapsed``.

    The window is clamped to the remaining life, so a run past
    the end of the schedule charges only what is left and a run
    on a fully depreciated asset charges exactly zero.
    """
    _require_non_negative("months_elapsed", months_elapsed)
    if isinstance(months, bool) or not isinstance(months, int) or months < 1:
        raise ValidationError("months must be a positive integer")
    schedule = straight_line_schedule(cost_cents, residual_cents, useful_life_months)
    return sum(schedule[months_elapsed : months_elapsed + months])


def book_value_cents(cost_cents: int, accumulated_cents: int) -> int:
    """Net book value; accumulated depreciation cannot exceed cost."""
    _require_non_negative("cost_cents", cost_cents)
    _require_non_negative("accumulated_cents", accumulated_cents)
    if accumulated_cents > cost_cents:
        raise ValidationError("accumulated_cents cannot exceed cost_cents")
    return cost_cents - accumulated_cents


MANAGER_LIMIT_CENTS = 500_000
"""Up to 5,000.00 a cost-centre manager may approve alone."""

DIRECTOR_LIMIT_CENTS = 5_000_000
"""Up to 50,000.00 needs a director; above that, the board."""

APPROVAL_RANK = {"manager": 1, "director": 2, "board": 3}


def required_approval_level(amount_cents: int) -> str:
    """Lowest approval level whose threshold covers ``amount_cents``."""
    _require_non_negative("amount_cents", amount_cents)
    if amount_cents <= MANAGER_LIMIT_CENTS:
        return "manager"
    if amount_cents <= DIRECTOR_LIMIT_CENTS:
        return "director"
    return "board"


def approval_covers(level: str, amount_cents: int) -> bool:
    """Whether ``level`` may approve ``amount_cents`` at the gate."""
    if level not in APPROVAL_RANK:
        raise ValidationError(f"approval level must be one of {', '.join(APPROVAL_RANK)}")
    return APPROVAL_RANK[level] >= APPROVAL_RANK[required_approval_level(amount_cents)]


def capex_ceiling_cents(requested_cents: int, contingency_bp: int) -> int:
    """Requested sum plus contingency, half-up: the approval ceiling."""
    _require_non_negative("requested_cents", requested_cents)
    require_percent_bp("contingency_bp", contingency_bp)
    return div_half_up(requested_cents * (BP_WHOLE + contingency_bp), BP_WHOLE)
