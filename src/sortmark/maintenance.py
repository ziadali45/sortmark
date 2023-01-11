"""Maintenance logic: work orders, schedules, spares, downtime.

Pure rules first: priority service levels, escalation as a work
order ages past its due date, exact integer-cent labour and parts
costing, preventive-schedule due computation, reorder arithmetic
and availability in basis points. Database operations below wrap
the record engine in single transactions, so a multi-step change
(starting work also moves the equipment, issuing a spare also
decrements stock and writes the movement ledger) commits or rolls
back as one unit. Status only ever moves through transitions.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.domain_maintenance import PRIORITIES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative
from sortmark.validation import add_days, days_between, require_date

# Days from opening to due date, by priority. Critical work is due
# the day it is opened; low-priority work gets a month.
PRIORITY_SLA_DAYS = {"critical": 0, "urgent": 1, "high": 3, "normal": 7, "low": 30}
OPEN_WORK_ORDER_STATUSES = ("open", "in_progress", "on_hold")


def _require_priority(priority: str) -> str:
    if priority not in PRIORITIES:
        raise ValidationError(f"priority must be one of {', '.join(PRIORITIES)}")
    return priority


def priority_rank(priority: str) -> int:
    """0 for low up to 4 for critical; ordering and escalation use it."""
    return PRIORITIES.index(_require_priority(priority))


def priority_at_rank(rank: int) -> str:
    """Priority for a rank, clamped to the low..critical range."""
    if isinstance(rank, bool) or not isinstance(rank, int):
        raise ValidationError("rank must be an integer")
    return PRIORITIES[max(0, min(rank, len(PRIORITIES) - 1))]


def due_on_for_priority(priority: str, opened_on: str) -> str:
    """Due date implied by the priority service level."""
    _require_priority(priority)
    return add_days("opened_on", opened_on, PRIORITY_SLA_DAYS[priority])


def work_order_days_overdue(due_on: str, on_date: str) -> int:
    """Days past due; zero or negative while still in service level."""
    if not due_on:
        require_date("on_date", on_date)
        return 0
    return days_between("due_on", due_on, "on_date", on_date)


def escalated_priority(priority: str, due_on: str, on_date: str) -> str:
    """Priority after ageing past due: +1 at 1, 4, 8 and 15 days over.

    Escalation never lowers a priority and never passes critical,
    so re-running it on the same date is idempotent.
    """
    overdue = work_order_days_overdue(due_on, on_date)
    steps = sum(1 for threshold in (1, 4, 8, 15) if overdue >= threshold)
    return priority_at_rank(priority_rank(priority) + steps)


def labour_cost_cents(labour_minutes: int, rate_cents_per_hour: int) -> int:
    """Labour charge for minutes at an hourly rate, half-up once."""
    require_non_negative("labour_minutes", labour_minutes)
    require_non_negative("rate_cents_per_hour", rate_cents_per_hour)
    return div_half_up(labour_minutes * rate_cents_per_hour, 60)


def parts_line_cost_cents(qty: int, unit_cost_cents: int) -> int:
    """Exact line cost; quantities and unit costs are integers."""
    require_non_negative("qty", qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    return qty * unit_cost_cents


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
