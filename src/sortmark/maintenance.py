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
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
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


def _row_int(row: dict[str, object], key: str) -> int:
    return int(str(row[key]))


def _check_assignee(store: Store, registry: SpecRegistry, values: dict[str, object]) -> None:
    user_id = values.get("assigned_user_id")
    if user_id is None:
        return
    user = get_record(store, registry, "user", int(str(user_id)))
    if user["status"] != "active":
        raise ConflictError(f"user {user['code']} is {user['status']}, cannot take work")


def open_work_order(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Open a work order, deriving its due date from priority.

    An explicit ``due_on`` wins over the service level. Preventive
    and inspection work cannot be opened on out-of-service kit;
    breakdown and corrective work can, since that is the repair.
    """
    prepared = {key: value for key, value in values.items() if value is not None}
    priority = str(prepared.get("priority", "normal"))
    _require_priority(priority)
    if not prepared.get("due_on"):
        prepared["due_on"] = due_on_for_priority(priority, str(prepared.get("opened_on", "")))
    else:
        require_date("due_on", prepared["due_on"])
    equipment = get_record(store, registry, "equipment", int(str(prepared["equipment_id"])))
    kind = str(prepared.get("kind", "corrective"))
    if equipment["status"] == "out_of_service" and kind in ("preventive", "inspection"):
        raise ConflictError(f"equipment {equipment['code']} is out_of_service")
    _check_assignee(store, registry, prepared)
    return create_record(store, registry, "work-order", prepared, actor=actor)


def _release_equipment(
    store: Store, registry: SpecRegistry, equipment_id: int, *, actor: str
) -> None:
    """Return kit to operational when no work remains in progress."""
    equipment = get_record(store, registry, "equipment", equipment_id)
    if equipment["status"] != "maintenance":
        return
    active = store.scalar(
        "SELECT COUNT(*) FROM work_orders WHERE equipment_id = ? AND status = 'in_progress'",
        (equipment_id,),
    )
    if int(str(active)) == 0:
        transition_record(store, registry, "equipment", equipment_id, "operational", actor=actor)


def start_work_order(
    store: Store, registry: SpecRegistry, work_order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Start work; operational equipment moves to maintenance with it."""
    order = get_record(store, registry, "work-order", work_order_id)
    equipment_id = _row_int(order, "equipment_id")
    equipment = get_record(store, registry, "equipment", equipment_id)
    with store.transaction():
        started = transition_record(
            store, registry, "work-order", work_order_id, "in_progress", actor=actor
        )
        if equipment["status"] == "operational":
            transition_record(
                store, registry, "equipment", equipment_id, "maintenance", actor=actor
            )
    return started


def hold_work_order(
    store: Store, registry: SpecRegistry, work_order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Park work (waiting on parts or access); kit stays in maintenance."""
    return transition_record(store, registry, "work-order", work_order_id, "on_hold", actor=actor)


def resume_work_order(
    store: Store, registry: SpecRegistry, work_order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Resume held work, moving the equipment back to maintenance."""
    return start_work_order(store, registry, work_order_id, actor=actor)


def cancel_work_order(
    store: Store,
    registry: SpecRegistry,
    work_order_id: int,
    *,
    closed_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Cancel work and release the equipment if nothing else is running."""
    order = get_record(store, registry, "work-order", work_order_id)
    if closed_on:
        require_date("closed_on", closed_on)
        if closed_on < str(order["opened_on"]):
            raise ValidationError("closed_on is before opened_on")
    with store.transaction():
        cancelled = transition_record(
            store, registry, "work-order", work_order_id, "cancelled", actor=actor
        )
        if closed_on:
            cancelled = update_record(
                store, registry, "work-order", work_order_id, {"closed_on": closed_on}, actor=actor
            )
        _release_equipment(store, registry, _row_int(order, "equipment_id"), actor=actor)
    return cancelled


def work_order_parts_cents(store: Store, work_order_id: int) -> int:
    """Net parts cost from issued lines, after returns, in cents."""
    total = store.scalar(
        "SELECT COALESCE(SUM(line_cost_cents), 0) FROM work_order_parts WHERE work_order_id = ?",
        (work_order_id,),
    )
    return int(str(total))


def _advance_schedule(
    store: Store, registry: SpecRegistry, schedule_id: int, done_on: str, *, actor: str
) -> dict[str, object]:
    schedule = get_record(store, registry, "maintenance-schedule", schedule_id)
    if schedule["status"] == "retired":
        raise ConflictError(f"schedule {schedule['code']} is retired")
    return update_record(
        store,
        registry,
        "maintenance-schedule",
        schedule_id,
        {
            "last_done_on": done_on,
            "next_due_on": next_due_on(done_on, _row_int(schedule, "interval_days")),
        },
        actor=actor,
    )


def complete_schedule(
    store: Store,
    registry: SpecRegistry,
    schedule_id: int,
    *,
    done_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark preventive work done; next due rolls one interval on.

    The equipment's last-service date moves with it, so the older
    equipment-due report and the schedule never disagree.
    """
    require_date("done_on", done_on)
    schedule = get_record(store, registry, "maintenance-schedule", schedule_id)
    with store.transaction():
        advanced = _advance_schedule(store, registry, schedule_id, done_on, actor=actor)
        update_record(
            store,
            registry,
            "equipment",
            _row_int(schedule, "equipment_id"),
            {"last_service_on": done_on},
            actor=actor,
        )
    return advanced


def complete_work_order(
    store: Store,
    registry: SpecRegistry,
    work_order_id: int,
    *,
    closed_on: str,
    labour_minutes: int | None = None,
    labour_rate_cents_per_hour: int | None = None,
    downtime_minutes: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete in-progress work with exact labour and parts costing.

    One transaction: cost fields, the done transition, equipment
    release and any linked schedule advancing. Completing work
    that never started fails the transition and rolls the costing
    back with it, leaving the record untouched.
    """
    require_date("closed_on", closed_on)
    order = get_record(store, registry, "work-order", work_order_id)
    if closed_on < str(order["opened_on"]):
        raise ValidationError("closed_on is before opened_on")
    minutes = _row_int(order, "labour_minutes") if labour_minutes is None else labour_minutes
    rate = (
        _row_int(order, "labour_rate_cents_per_hour")
        if labour_rate_cents_per_hour is None
        else labour_rate_cents_per_hour
    )
    downtime = _row_int(order, "downtime_minutes") if downtime_minutes is None else downtime_minutes
    require_non_negative("downtime_minutes", downtime)
    cost = work_order_cost(minutes, rate, work_order_parts_cents(store, work_order_id))
    values: dict[str, object] = {
        "closed_on": closed_on,
        "labour_minutes": minutes,
        "labour_rate_cents_per_hour": rate,
        "labour_cost_cents": cost.labour_cents,
        "parts_cost_cents": cost.parts_cents,
        "total_cost_cents": cost.total_cents,
        "downtime_minutes": downtime,
    }
    with store.transaction():
        update_record(store, registry, "work-order", work_order_id, values, actor=actor)
        completed = transition_record(
            store, registry, "work-order", work_order_id, "done", actor=actor
        )
        if order["schedule_id"] is not None:
            _advance_schedule(
                store, registry, _row_int(order, "schedule_id"), closed_on, actor=actor
            )
            update_record(
                store,
                registry,
                "equipment",
                _row_int(order, "equipment_id"),
                {"last_service_on": closed_on},
                actor=actor,
            )
        _release_equipment(store, registry, _row_int(order, "equipment_id"), actor=actor)
    return completed


def generate_due_work_orders(
    store: Store,
    registry: SpecRegistry,
    *,
    on_date: str,
    code_prefix: str,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Raise preventive work orders for schedules inside their lead.

    A schedule with work already open is skipped, so running this
    daily never duplicates. Priority comes from how overdue the
    schedule is; the whole batch is one transaction.
    """
    require_date("on_date", on_date)
    if not code_prefix or len(code_prefix) > 12:
        raise ValidationError("code_prefix must be 1 to 12 characters")
    schedules = store.query(
        "SELECT * FROM maintenance_schedules WHERE status = 'active' ORDER BY next_due_on, code"
    )
    created: list[dict[str, object]] = []
    with store.transaction():
        for schedule in schedules:
            due = schedule_due(
                str(schedule["next_due_on"]),
                _row_int(schedule, "lead_days"),
                on_date,
                _row_int(schedule, "interval_days"),
            )
            if due.state == "scheduled":
                continue
            open_count = store.scalar(
                "SELECT COUNT(*) FROM work_orders WHERE schedule_id = ? "
                "AND status IN ('open', 'in_progress', 'on_hold')",
                (schedule["id"],),
            )
            if int(str(open_count)) > 0:
                continue
            values: dict[str, object] = {
                "code": f"{code_prefix}-{schedule['code']}",
                "equipment_id": schedule["equipment_id"],
                "title": schedule["title"],
                "kind": "preventive",
                "priority": due.escalation,
                "assigned_user_id": schedule["assigned_user_id"],
                "schedule_id": schedule["id"],
                "opened_on": on_date,
                "due_on": schedule["next_due_on"],
                "estimated_minutes": schedule["estimated_minutes"],
            }
            created.append(open_work_order(store, registry, values, actor=actor))
    return created


def escalate_overdue_work_orders(
    store: Store,
    registry: SpecRegistry,
    *,
    on_date: str,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Raise priority on open work past its due date, in one batch.

    Returns one row per order actually raised; orders already at
    their escalated priority are left alone, so a second run on
    the same date returns an empty list.
    """
    require_date("on_date", on_date)
    orders = store.query(
        "SELECT * FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold') "
        "AND due_on != '' AND due_on < date(?) ORDER BY due_on, code",
        (on_date,),
    )
    raised: list[dict[str, object]] = []
    with store.transaction():
        for order in orders:
            target = escalated_priority(str(order["priority"]), str(order["due_on"]), on_date)
            if priority_rank(target) <= priority_rank(str(order["priority"])):
                continue
            update_record(
                store,
                registry,
                "work-order",
                _row_int(order, "id"),
                {"priority": target},
                actor=actor,
            )
            raised.append(
                {
                    "id": order["id"],
                    "code": order["code"],
                    "from_priority": order["priority"],
                    "to_priority": target,
                    "days_overdue": work_order_days_overdue(str(order["due_on"]), on_date),
                }
            )
    return raised


def _require_positive_qty(qty: int) -> int:
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValidationError("qty must be a positive integer")
    return qty


def _record_movement(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    work_order_id: int | None,
    kind: str,
    qty_delta: int,
    balance_after: int,
    unit_cost_cents: int,
    occurred_on: str,
    reference: str = "",
    actor: str,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "spare_part_id": spare_part_id,
        "kind": kind,
        "qty_delta": qty_delta,
        "balance_after": balance_after,
        "unit_cost_cents": unit_cost_cents,
        "value_cents": qty_delta * unit_cost_cents,
        "reference": reference,
        "occurred_on": occurred_on,
    }
    if work_order_id is not None:
        values["work_order_id"] = work_order_id
    return create_record(store, registry, "spare-movement", values, actor=actor)


def receive_spare(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    qty: int,
    unit_cost_cents: int,
    occurred_on: str,
    reference: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Receive stock at a unit cost, blending the stored average.

    Stock, blended cost and the movement ledger move together; a
    duplicate movement code rolls the receipt back entirely.
    """
    _require_positive_qty(qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    require_date("occurred_on", occurred_on)
    part = get_record(store, registry, "spare-part", spare_part_id)
    if part["status"] == "obsolete":
        raise ConflictError(f"spare part {part['code']} is obsolete")
    stock_after = _row_int(part, "stock_qty") + qty
    blended = weighted_average_cost_cents(
        _row_int(part, "stock_qty"), _row_int(part, "unit_cost_cents"), qty, unit_cost_cents
    )
    with store.transaction():
        updated = update_record(
            store,
            registry,
            "spare-part",
            spare_part_id,
            {"stock_qty": stock_after, "unit_cost_cents": blended},
            actor=actor,
        )
        movement = _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=spare_part_id,
            work_order_id=None,
            kind="receipt",
            qty_delta=qty,
            balance_after=stock_after,
            unit_cost_cents=unit_cost_cents,
            occurred_on=occurred_on,
            reference=reference,
            actor=actor,
        )
    return {"spare_part": updated, "movement": movement, "stock_qty": stock_after}


def issue_spare(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    work_order_id: int,
    spare_part_id: int,
    qty: int,
    issued_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue spares to open work at the part's current unit cost.

    One transaction: the part line, the stock decrement, the
    movement ledger and the work order's parts/total cost. Stock
    can never go negative and quarantined or obsolete parts
    cannot be issued.
    """
    _require_positive_qty(qty)
    require_date("issued_on", issued_on)
    order = get_record(store, registry, "work-order", work_order_id)
    if order["status"] not in OPEN_WORK_ORDER_STATUSES:
        raise ConflictError(f"work order {order['code']} is {order['status']}, not open")
    part = get_record(store, registry, "spare-part", spare_part_id)
    if part["status"] != "active":
        raise ConflictError(f"spare part {part['code']} is {part['status']}, cannot issue")
    stock = _row_int(part, "stock_qty")
    if qty > stock:
        raise ConflictError(f"spare part {part['code']} has {stock} in stock, need {qty}")
    unit_cost = _row_int(part, "unit_cost_cents")
    line_cost = parts_line_cost_cents(qty, unit_cost)
    stock_after = stock - qty
    with store.transaction():
        line = create_record(
            store,
            registry,
            "work-order-part",
            {
                "code": code,
                "work_order_id": work_order_id,
                "spare_part_id": spare_part_id,
                "qty": qty,
                "unit_cost_cents": unit_cost,
                "line_cost_cents": line_cost,
                "issued_on": issued_on,
            },
            actor=actor,
        )
        update_record(
            store, registry, "spare-part", spare_part_id, {"stock_qty": stock_after}, actor=actor
        )
        _record_movement(
            store,
            registry,
            code=f"{code}-MOV",
            spare_part_id=spare_part_id,
            work_order_id=work_order_id,
            kind="issue",
            qty_delta=-qty,
            balance_after=stock_after,
            unit_cost_cents=unit_cost,
            occurred_on=issued_on,
            actor=actor,
        )
        parts_cents = work_order_parts_cents(store, work_order_id)
        updated_order = update_record(
            store,
            registry,
            "work-order",
            work_order_id,
            {
                "parts_cost_cents": parts_cents,
                "total_cost_cents": _row_int(order, "labour_cost_cents") + parts_cents,
            },
            actor=actor,
        )
    return {
        "line": line,
        "stock_qty": stock_after,
        "parts_cost_cents": parts_cents,
        "total_cost_cents": updated_order["total_cost_cents"],
        "reorder_needed": reorder_needed(stock_after, _row_int(part, "reorder_point")),
    }


def return_spare(
    store: Store,
    registry: SpecRegistry,
    line_id: int,
    *,
    code: str,
    qty: int,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return unused spares from a line back into stock.

    Partial returns keep the line partially_returned with its net
    cost reduced; returning the rest closes it. Completed work
    orders keep their frozen cost, so returns must land first.
    """
    _require_positive_qty(qty)
    require_date("returned_on", returned_on)
    line = get_record(store, registry, "work-order-part", line_id)
    if line["status"] not in ("issued", "partially_returned"):
        raise ConflictError(f"part line {line['code']} is {line['status']}, cannot return")
    outstanding = _row_int(line, "qty") - _row_int(line, "returned_qty")
    if qty > outstanding:
        raise ConflictError(f"part line {line['code']} has {outstanding} outstanding, not {qty}")
    order = get_record(store, registry, "work-order", _row_int(line, "work_order_id"))
    if order["status"] not in OPEN_WORK_ORDER_STATUSES:
        raise ConflictError(f"work order {order['code']} is {order['status']}, cost is frozen")
    part = get_record(store, registry, "spare-part", _row_int(line, "spare_part_id"))
    returned_total = _row_int(line, "returned_qty") + qty
    stock_after = _row_int(part, "stock_qty") + qty
    net_cost = (_row_int(line, "qty") - returned_total) * _row_int(line, "unit_cost_cents")
    target = "returned" if returned_total == _row_int(line, "qty") else "partially_returned"
    with store.transaction():
        update_record(
            store,
            registry,
            "work-order-part",
            line_id,
            {
                "returned_qty": returned_total,
                "line_cost_cents": net_cost,
                "returned_on": returned_on,
            },
            actor=actor,
        )
        if target != line["status"]:
            transition_record(store, registry, "work-order-part", line_id, target, actor=actor)
        update_record(
            store,
            registry,
            "spare-part",
            _row_int(line, "spare_part_id"),
            {"stock_qty": stock_after},
            actor=actor,
        )
        _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=_row_int(line, "spare_part_id"),
            work_order_id=_row_int(line, "work_order_id"),
            kind="return",
            qty_delta=qty,
            balance_after=stock_after,
            unit_cost_cents=_row_int(line, "unit_cost_cents"),
            occurred_on=returned_on,
            actor=actor,
        )
        parts_cents = work_order_parts_cents(store, _row_int(line, "work_order_id"))
        update_record(
            store,
            registry,
            "work-order",
            _row_int(line, "work_order_id"),
            {
                "parts_cost_cents": parts_cents,
                "total_cost_cents": _row_int(order, "labour_cost_cents") + parts_cents,
            },
            actor=actor,
        )
    return {
        "line_id": line_id,
        "status": target,
        "returned_qty": returned_total,
        "stock_qty": stock_after,
        "parts_cost_cents": parts_cents,
    }


def adjust_spare_stock(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    qty_delta: int,
    occurred_on: str,
    kind: str = "adjustment",
    reference: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Stocktake correction or write-off, ledgered like any movement."""
    if isinstance(qty_delta, bool) or not isinstance(qty_delta, int) or qty_delta == 0:
        raise ValidationError("qty_delta must be a non-zero integer")
    if kind not in ("adjustment", "write_off"):
        raise ValidationError("kind must be adjustment or write_off")
    if kind == "write_off" and qty_delta > 0:
        raise ValidationError("write_off qty_delta must be negative")
    require_date("occurred_on", occurred_on)
    part = get_record(store, registry, "spare-part", spare_part_id)
    stock_after = _row_int(part, "stock_qty") + qty_delta
    if stock_after < 0:
        raise ConflictError(f"spare part {part['code']} stock would go negative")
    with store.transaction():
        updated = update_record(
            store, registry, "spare-part", spare_part_id, {"stock_qty": stock_after}, actor=actor
        )
        movement = _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=spare_part_id,
            work_order_id=None,
            kind=kind,
            qty_delta=qty_delta,
            balance_after=stock_after,
            unit_cost_cents=_row_int(part, "unit_cost_cents"),
            occurred_on=occurred_on,
            reference=reference,
            actor=actor,
        )
    return {"spare_part": updated, "movement": movement, "stock_qty": stock_after}


def record_downtime(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a downtime event, accumulating onto its work order.

    Duration cannot exceed the planned minutes it is measured
    against, and a linked work order must belong to the same
    equipment, so availability figures stay honest.
    """
    prepared = {key: value for key, value in values.items() if value is not None}
    duration = int(str(prepared.get("duration_minutes", 0)))
    planned = int(str(prepared.get("planned_minutes", 0)))
    require_non_negative("duration_minutes", duration)
    require_non_negative("planned_minutes", planned)
    if planned > 0 and duration > planned:
        raise ValidationError("duration_minutes cannot exceed planned_minutes")
    downtime_end_minute(int(str(prepared.get("start_minute", 0))), duration)
    order: dict[str, object] | None = None
    if prepared.get("work_order_id") is not None:
        order = get_record(store, registry, "work-order", int(str(prepared["work_order_id"])))
        if _row_int(order, "equipment_id") != int(str(prepared["equipment_id"])):
            raise ConflictError("downtime equipment does not match the work order")
    with store.transaction():
        event = create_record(store, registry, "downtime-event", prepared, actor=actor)
        if order is not None:
            update_record(
                store,
                registry,
                "work-order",
                _row_int(order, "id"),
                {"downtime_minutes": _row_int(order, "downtime_minutes") + duration},
                actor=actor,
            )
    result = dict(event)
    result["end_minute"] = downtime_end_minute(int(str(event["start_minute"])), duration)
    if planned > 0:
        result["availability_bp"] = availability_bp(planned, duration)
    return result


def verify_downtime(
    store: Store, registry: SpecRegistry, event_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a recorded downtime event for reporting."""
    return transition_record(store, registry, "downtime-event", event_id, "verified", actor=actor)


def overdue_schedules(store: Store, on_date: str) -> list[dict[str, object]]:
    """Active schedules past due, most overdue first, with escalation."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT s.*, e.code AS equipment_code FROM maintenance_schedules s "
        "JOIN equipment e ON e.id = s.equipment_id "
        "WHERE s.status = 'active' AND s.next_due_on < date(?) "
        "ORDER BY s.next_due_on, s.code",
        (on_date,),
    )
    result: list[dict[str, object]] = []
    for row in rows:
        due = schedule_due(
            str(row["next_due_on"]),
            _row_int(row, "lead_days"),
            on_date,
            _row_int(row, "interval_days"),
        )
        enriched = dict(row)
        enriched["days_overdue"] = -due.days_until_due
        enriched["escalation"] = due.escalation
        result.append(enriched)
    return result
