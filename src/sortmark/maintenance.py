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


def reorder_needed(stock_qty: int, reorder_point: int) -> bool:
    """True at or below the reorder point (zero point means unset)."""
    require_non_negative("stock_qty", stock_qty)
    require_non_negative("reorder_point", reorder_point)
    return reorder_point > 0 and stock_qty <= reorder_point


def suggested_reorder_qty(stock_qty: int, reorder_point: int, reorder_qty: int) -> int:
    """Units to order to get back above the point by the batch size.

    Ordering ``reorder_qty`` when set; otherwise enough to reach
    twice the reorder point. Zero when no reorder is needed.
    """
    require_non_negative("reorder_qty", reorder_qty)
    if not reorder_needed(stock_qty, reorder_point):
        return 0
    if reorder_qty > 0:
        return reorder_qty
    return 2 * reorder_point - stock_qty


def stock_value_cents(stock_qty: int, unit_cost_cents: int) -> int:
    """Inventory value of a spare line at its unit cost, exact."""
    return parts_line_cost_cents(stock_qty, unit_cost_cents)


def weighted_average_cost_cents(
    stock_qty: int, unit_cost_cents: int, received_qty: int, received_unit_cost_cents: int
) -> int:
    """Blended unit cost after a receipt, half-up to whole cents."""
    require_non_negative("stock_qty", stock_qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    require_non_negative("received_unit_cost_cents", received_unit_cost_cents)
    if isinstance(received_qty, bool) or not isinstance(received_qty, int) or received_qty < 1:
        raise ValidationError("received_qty must be a positive integer")
    total_value = stock_qty * unit_cost_cents + received_qty * received_unit_cost_cents
    return div_half_up(total_value, stock_qty + received_qty)


def availability_bp(planned_minutes: int, downtime_minutes: int) -> int:
    """Uptime share of planned minutes in basis points, floored.

    Exact integer arithmetic: 960 planned and 96 down is 9000 bp.
    Downtime beyond the plan is a caller error here; reports clamp
    before calling so a bad event cannot hide in an aggregate.
    """
    require_non_negative("planned_minutes", planned_minutes)
    require_non_negative("downtime_minutes", downtime_minutes)
    if downtime_minutes > planned_minutes:
        raise ValidationError("downtime_minutes cannot exceed planned_minutes")
    if planned_minutes == 0:
        return 0
    return ratio_bp(planned_minutes - downtime_minutes, planned_minutes)


def downtime_share_bp(planned_minutes: int, downtime_minutes: int) -> int:
    """Downtime share of planned minutes; complements availability."""
    require_non_negative("planned_minutes", planned_minutes)
    require_non_negative("downtime_minutes", downtime_minutes)
    if downtime_minutes > planned_minutes:
        raise ValidationError("downtime_minutes cannot exceed planned_minutes")
    return ratio_bp(downtime_minutes, planned_minutes)


def mttr_minutes(total_downtime_minutes: int, failures: int) -> int:
    """Mean time to repair, half-up; zero failures reports zero."""
    require_non_negative("total_downtime_minutes", total_downtime_minutes)
    require_non_negative("failures", failures)
    if failures == 0:
        return 0
    return div_half_up(total_downtime_minutes, failures)


def mtbf_minutes(operating_minutes: int, failures: int) -> int:
    """Mean operating minutes between failures, half-up."""
    require_non_negative("operating_minutes", operating_minutes)
    require_non_negative("failures", failures)
    if failures == 0:
        return 0
    return div_half_up(operating_minutes, failures)


def downtime_end_minute(start_minute: int, duration_minutes: int) -> int:
    """Minute of day downtime ends, wrapping past midnight."""
    if isinstance(start_minute, bool) or not isinstance(start_minute, int):
        raise ValidationError("start_minute must be an integer")
    if not 0 <= start_minute <= 1439:
        raise ValidationError("start_minute must be between 0 and 1439")
    require_non_negative("duration_minutes", duration_minutes)
    return (start_minute + duration_minutes) % 1440
