"""Pure finance arithmetic: variance, allocation, depreciation.

Every figure is exact integer cents. Variance basis points
round half away from zero once; allocation shares sum to
the total to the cent; depreciation puts its exact
remainder in the final period. Budget, forecast and accrual
operations live in :mod:`sortmark.finance`, which
re-exports these names.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.energy_allocation import allocate_largest_remainder
from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.validation import require_percent_bp


@dataclass(frozen=True)
class Variance:
    """Planned versus actual: variance is actual minus planned.

    ``variance_bp`` rounds half-up; ``spent_bp`` floors so
    consumption is never overstated.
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
    """Apportion ``total_cents`` by weights, exactly.

    Weights are normalised by their own sum; shares floor, then
    leftover cents go to the largest remainders, ties by position.
    """
    _require_non_negative("total_cents", total_cents)
    if not weights_bp:
        raise ValidationError("weights_bp must not be empty")
    weights = tuple(
        require_percent_bp(f"weights_bp[{index}]", weight)
        for index, weight in enumerate(weights_bp)
    )
    if sum(weights) == 0:
        raise ValidationError("weights_bp must sum to a positive total")
    return allocate_largest_remainder(total_cents, weights)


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
    """Monthly charges summing to cost minus residual; the final
    month carries the exact remainder."""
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
    """Charge for ``months`` after ``months_elapsed``, clamped to
    the remaining life (zero once fully depreciated)."""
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
