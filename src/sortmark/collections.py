"""Collections operations: rounds, stops, containers, service points.

Round totals move only through stop collections and weighings,
each in one transaction with its checks under the write lock.
A missed stop creates its missed-collection record in the same
commit, and a service point's next due date rolls from the
collection that actually happened. Reports live in
:mod:`sortmark.collections_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import add_days, days_between

STANDARD_SHIFT_MINUTES = 480


def completion_bp(completed_stops: int, planned_stops: int) -> int:
    """Share of planned stops completed, in basis points."""
    require_non_negative("completed_stops", completed_stops)
    require_non_negative("planned_stops", planned_stops)
    if completed_stops > planned_stops:
        raise ValidationError("completed_stops cannot exceed planned_stops")
    if planned_stops == 0:
        return 0
    return ratio_bp(completed_stops, planned_stops)


def kg_per_stop(collected_kg: int, completed_stops: int) -> int:
    """Average kilograms per completed stop, half-up."""
    require_non_negative("collected_kg", collected_kg)
    require_positive("completed_stops", completed_stops)
    return div_half_up(collected_kg, completed_stops)


def yield_bp(collected_kg: int, planned_kg: int) -> int:
    """Collected weight against plan, in basis points."""
    require_non_negative("collected_kg", collected_kg)
    require_non_negative("planned_kg", planned_kg)
    if planned_kg == 0:
        return 0
    return ratio_bp(collected_kg, planned_kg)


def missed_rate_bp(missed_stops: int, planned_stops: int) -> int:
    """Missed share of planned stops, in basis points."""
    require_non_negative("missed_stops", missed_stops)
    require_non_negative("planned_stops", planned_stops)
    if missed_stops > planned_stops:
        raise ValidationError("missed_stops cannot exceed planned_stops")
    if planned_stops == 0:
        return 0
    return ratio_bp(missed_stops, planned_stops)


def container_fill_bp(current_kg: int, capacity_kg: int) -> int:
    """Container fill share in basis points, floored."""
    require_non_negative("current_kg", current_kg)
    require_positive("capacity_kg", capacity_kg)
    if current_kg > capacity_kg:
        raise ValidationError("current_kg cannot exceed capacity_kg")
    return ratio_bp(current_kg, capacity_kg)


def net_weight_kg(gross_kg: int, tare_kg: int) -> int:
    """Weighbridge net from gross and tare."""
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("tare_kg", tare_kg)
    if tare_kg > gross_kg:
        raise ValidationError("tare_kg cannot exceed gross_kg")
    return gross_kg - tare_kg


def overtime_minutes(minutes_worked: int) -> int:
    """Crew minutes past a standard shift."""
    require_non_negative("minutes_worked", minutes_worked)
    return max(0, minutes_worked - STANDARD_SHIFT_MINUTES)


def next_due_date(last_collected_on: str, frequency_days: int) -> str:
    """Next service due date one frequency after a collection."""
    require_positive("frequency_days", frequency_days)
    return add_days("last_collected_on", last_collected_on, frequency_days)


def overdue_days(next_due_on: str, on_date: str) -> int:
    """Whole days a service point is past due, never negative."""
    return max(0, days_between("next_due_on", next_due_on, "on_date", on_date))
