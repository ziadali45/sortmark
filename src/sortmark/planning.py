"""Production planning: feasibility, freeze, reservations, variance.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`, rounded half-up once where a rate is
stored, and floored where a reported rate must never overstate
performance. Multi-step operations (freezing a plan, reserving
capacity, approving a downtime window, completing a plan) run in
one transaction and move records only through their declared
status transitions, so a refused step leaves no half-frozen plan
behind. Reports live in :mod:`sortmark.planning_reports`. This
module plans and compares; it never records a run or a shift.
"""

from __future__ import annotations

from fractions import Fraction

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative

LIVE_PLAN_LINE_STATUSES = ("planned", "scheduled", "in_progress", "completed")
LIVE_RESERVATION_STATUSES = ("held", "confirmed")


def variance_kg(planned_kg: int, actual_kg: int) -> int:
    """Signed plan-versus-actual difference: actual minus planned."""
    _require_non_negative("planned_kg", planned_kg)
    _require_non_negative("actual_kg", actual_kg)
    return actual_kg - planned_kg


def variance_bp(planned_kg: int, actual_kg: int) -> int:
    """Signed variance in basis points of plan, half-up once.

    Unplanned production against a zero plan reports a full
    10000 bp rather than dividing by zero, so it always breaches
    any sane variance threshold; zero against zero is zero.
    """
    diff = variance_kg(planned_kg, actual_kg)
    if planned_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up(diff * BP_WHOLE, planned_kg)


def utilisation_bp(planned_kg: int, effective_capacity_kg: int) -> int:
    """Planned share of effective capacity in bp, floored.

    Flooring is deliberate: utilisation never overstates how full
    a line is. Over-planning reports above 10000 bp, not clamped,
    so feasibility checks can see the true overload.
    """
    return ratio_bp(planned_kg, effective_capacity_kg)


def effective_capacity_kg(
    capacity_kg: int, available_minutes: int, downtime_minutes: int
) -> int:
    """Capacity left after planned downtime, half-up once.

    ``capacity_kg`` is the nameplate for ``available_minutes``;
    downtime removes its exact minute share. Downtime beyond the
    available minutes is a contradiction, not a negative capacity.
    """
    _require_non_negative("capacity_kg", capacity_kg)
    _require_non_negative("available_minutes", available_minutes)
    _require_non_negative("downtime_minutes", downtime_minutes)
    if available_minutes == 0:
        if downtime_minutes > 0:
            raise ValidationError("downtime_minutes exceeds available_minutes")
        return 0
    if downtime_minutes > available_minutes:
        raise ValidationError("downtime_minutes exceeds available_minutes")
    productive = available_minutes - downtime_minutes
    return div_half_up(capacity_kg * productive, available_minutes)


def forecast_error_bp(forecast_kg: int, actual_kg: int) -> int:
    """Absolute percentage error of one forecast, in bp, half-up."""
    _require_non_negative("forecast_kg", forecast_kg)
    _require_non_negative("actual_kg", actual_kg)
    if forecast_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up(abs(actual_kg - forecast_kg) * BP_WHOLE, forecast_kg)


def forecast_bias_bp(forecast_kg: int, actual_kg: int) -> int:
    """Signed forecast error in bp: positive means under-forecast."""
    _require_non_negative("forecast_kg", forecast_kg)
    _require_non_negative("actual_kg", actual_kg)
    if forecast_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up((actual_kg - forecast_kg) * BP_WHOLE, forecast_kg)


def _exact_mean_bp(terms: list[Fraction]) -> int:
    if not terms:
        raise ValidationError("at least one forecast period is required")
    mean = sum(terms, Fraction(0)) / len(terms) * BP_WHOLE
    return div_half_up(mean.numerator, mean.denominator)


def mape_bp(pairs: list[tuple[int, int]]) -> int:
    """Exact mean absolute percentage error in bp over periods.

    Each period contributes ``|actual - forecast| / forecast`` as
    an exact fraction; the mean is rounded half-up once at the
    end, never per period, so no rounding error accumulates. A
    zero forecast has no defined percentage error and is refused
    rather than silently dropped from the mean.
    """
    terms: list[Fraction] = []
    for forecast_kg, actual_kg in pairs:
        _require_non_negative("forecast_kg", forecast_kg)
        _require_non_negative("actual_kg", actual_kg)
        if forecast_kg == 0:
            raise ValidationError("MAPE is undefined for a zero forecast")
        terms.append(Fraction(abs(actual_kg - forecast_kg), forecast_kg))
    return _exact_mean_bp(terms)


def mean_bias_bp(pairs: list[tuple[int, int]]) -> int:
    """Exact signed mean percentage error in bp; see :func:`mape_bp`."""
    terms: list[Fraction] = []
    for forecast_kg, actual_kg in pairs:
        _require_non_negative("forecast_kg", forecast_kg)
        _require_non_negative("actual_kg", actual_kg)
        if forecast_kg == 0:
            raise ValidationError("bias is undefined for a zero forecast")
        terms.append(Fraction(actual_kg - forecast_kg, forecast_kg))
    return _exact_mean_bp(terms)
