"""Pure maintenance rules: priority, escalation, costing, due dates.

No database access; :mod:`sortmark.maintenance` composes these.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.domain_maintenance import PRIORITIES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative
from sortmark.validation import add_days, days_between, require_date

# Days from opening to due date, by priority.
PRIORITY_SLA_DAYS = {"critical": 0, "urgent": 1, "high": 3, "normal": 7, "low": 30}


def require_priority(priority: str) -> str:
    if priority not in PRIORITIES:
        raise ValidationError(f"priority must be one of {', '.join(PRIORITIES)}")
    return priority


def priority_rank(priority: str) -> int:
    """0 for low up to 4 for critical; ordering and escalation use it."""
    return PRIORITIES.index(require_priority(priority))


def priority_at_rank(rank: int) -> str:
    """Priority for a rank, clamped to the low..critical range."""
    if isinstance(rank, bool) or not isinstance(rank, int):
        raise ValidationError("rank must be an integer")
    return PRIORITIES[max(0, min(rank, len(PRIORITIES) - 1))]


def due_on_for_priority(priority: str, opened_on: str) -> str:
    """Due date implied by the priority service level."""
    require_priority(priority)
    return add_days("opened_on", opened_on, PRIORITY_SLA_DAYS[priority])


def work_order_days_overdue(due_on: str, on_date: str) -> int:
    """Days past due; zero or negative while still in service level."""
    if not due_on:
        require_date("on_date", on_date)
        return 0
    return days_between("due_on", due_on, "on_date", on_date)


def escalated_priority(priority: str, due_on: str, on_date: str) -> str:
    """Priority floor after ageing past due.

    One day over floors at high, four at urgent, eight at
    critical. Escalation never lowers a priority, and because it
    is a floor rather than a step, re-running it on the same date
    is idempotent.
    """
    overdue = work_order_days_overdue(due_on, on_date)
    floor = "low"
    for threshold, level in ((1, "high"), (4, "urgent"), (8, "critical")):
        if overdue >= threshold:
            floor = level
    return priority_at_rank(max(priority_rank(priority), priority_rank(floor)))


def labour_cost_cents(labour_minutes: int, rate_cents_per_hour: int) -> int:
    """Labour charge for minutes at an hourly rate, half-up once."""
    require_non_negative("labour_minutes", labour_minutes)
    require_non_negative("rate_cents_per_hour", rate_cents_per_hour)
    return div_half_up(labour_minutes * rate_cents_per_hour, 60)


@dataclass(frozen=True)
class WorkOrderCost:
    """Itemised work-order cost in integer cents."""

    labour_cents: int
    parts_cents: int
    total_cents: int


def work_order_cost(
    labour_minutes: int, rate_cents_per_hour: int, parts_cents: int
) -> WorkOrderCost:
    """Labour plus parts; the total is their exact sum."""
    require_non_negative("parts_cents", parts_cents)
    labour = labour_cost_cents(labour_minutes, rate_cents_per_hour)
    return WorkOrderCost(
        labour_cents=labour,
        parts_cents=parts_cents,
        total_cents=labour + parts_cents,
    )


def cost_variance_bp(estimated_minutes: int, actual_minutes: int) -> int:
    """Actual minutes as basis points of estimate; 0 if unestimated."""
    require_non_negative("estimated_minutes", estimated_minutes)
    require_non_negative("actual_minutes", actual_minutes)
    return ratio_bp(actual_minutes, estimated_minutes)


def next_due_on(last_done_on: str, interval_days: int) -> str:
    """Next preventive due date one interval after completion."""
    if isinstance(interval_days, bool) or not isinstance(interval_days, int) or interval_days < 1:
        raise ValidationError("interval_days must be a positive integer")
    return add_days("last_done_on", last_done_on, interval_days)


@dataclass(frozen=True)
class ScheduleDue:
    """Where a preventive schedule sits against a date."""

    state: str  # scheduled, due_soon, due, overdue
    days_until_due: int  # negative once overdue
    escalation: str  # priority a generated work order should carry


def schedule_due(next_due: str, lead_days: int, on_date: str, interval_days: int) -> ScheduleDue:
    """Classify a schedule: overdue, due today, inside lead, or later.

    Escalation for overdue work rises with how much of the interval
    has been missed: any miss is high, a quarter interval urgent,
    half an interval or more critical.
    """
    require_non_negative("lead_days", lead_days)
    if isinstance(interval_days, bool) or not isinstance(interval_days, int) or interval_days < 1:
        raise ValidationError("interval_days must be a positive integer")
    days_until = days_between("on_date", on_date, "next_due_on", next_due)
    if days_until < 0:
        overdue = -days_until
        if overdue * 2 >= interval_days:
            escalation = "critical"
        elif overdue * 4 >= interval_days:
            escalation = "urgent"
        else:
            escalation = "high"
        return ScheduleDue(state="overdue", days_until_due=days_until, escalation=escalation)
    if days_until == 0:
        return ScheduleDue(state="due", days_until_due=0, escalation="high")
    if days_until <= lead_days:
        return ScheduleDue(state="due_soon", days_until_due=days_until, escalation="normal")
    return ScheduleDue(state="scheduled", days_until_due=days_until, escalation="normal")
