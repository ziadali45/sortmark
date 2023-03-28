"""Maintenance CLI commands: work orders, schedules, spares, downtime.

Entity groups cover record CRUD; these commands run the domain
rules in :mod:`sortmark.maintenance`, :mod:`sortmark.spares` and
:mod:`sortmark.downtime`, plus the aggregates in
:mod:`sortmark.maintenance_reports`, so nothing maintenance is
library-only. Every handler returns JSON-serialisable data and
records ``--actor`` through the domain functions.
"""

from __future__ import annotations

import argparse
from typing import TypeAlias

from sortmark.downtime import record_downtime, verify_downtime
from sortmark.maintenance import (
    cancel_work_order,
    complete_schedule,
    complete_work_order,
    escalate_overdue_work_orders,
    generate_due_work_orders,
    hold_work_order,
    open_work_order,
    overdue_schedules,
    resume_work_order,
    start_work_order,
)
from sortmark.maintenance_reports import (
    availability_by_equipment,
    low_stock_report,
    maintenance_summary,
    overdue_work_orders,
)
from sortmark.spares import adjust_spare_stock, issue_spare, receive_spare, return_spare

SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def _add_open_work_order(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("open-work-order", help="open work with a priority due date")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--equipment-id", type=int, required=True)
    cmd.add_argument("--title", required=True)
    cmd.add_argument("--kind", default="corrective")
    cmd.add_argument("--priority", default="normal")
    cmd.add_argument("--assigned-user-id", type=int, default=None)
    cmd.add_argument("--schedule-id", type=int, default=None)
    cmd.add_argument("--opened-on", required=True, help="ISO date")
    cmd.add_argument("--due-on", default=None, help="ISO date; default from priority")
    cmd.add_argument("--estimated-minutes", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: open_work_order(
            store,
            reg,
            {
                "code": args.code,
                "equipment_id": args.equipment_id,
                "title": args.title,
                "kind": args.kind,
                "priority": args.priority,
                "assigned_user_id": args.assigned_user_id,
                "schedule_id": args.schedule_id,
                "opened_on": args.opened_on,
                "due_on": args.due_on,
                "estimated_minutes": args.estimated_minutes,
            },
            actor=args.actor,
        )
    )


def _add_work_order_moves(subparsers: SubParsers) -> None:
    for name, func, help_text in (
        ("start-work-order", start_work_order, "start work; kit to maintenance"),
        ("hold-work-order", hold_work_order, "park work on hold"),
        ("resume-work-order", resume_work_order, "resume held work"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--work-order-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(
                store, reg, args.work_order_id, actor=args.actor
            )
        )
    cancel = subparsers.add_parser("cancel-work-order", help="cancel work, release kit")
    cancel.add_argument("--work-order-id", type=int, required=True)
    cancel.add_argument("--closed-on", default="", help="ISO date")
    cancel.set_defaults(
        handler=lambda store, reg, args: cancel_work_order(
            store, reg, args.work_order_id, closed_on=args.closed_on, actor=args.actor
        )
    )
    complete = subparsers.add_parser("complete-work-order", help="complete work with costing")
    complete.add_argument("--work-order-id", type=int, required=True)
    complete.add_argument("--closed-on", required=True, help="ISO date")
    complete.add_argument("--labour-minutes", type=int, default=None)
    complete.add_argument("--labour-rate-cents-per-hour", type=int, default=None)
    complete.add_argument("--downtime-minutes", type=int, default=None)
    complete.set_defaults(
        handler=lambda store, reg, args: complete_work_order(
            store,
            reg,
            args.work_order_id,
            closed_on=args.closed_on,
            labour_minutes=args.labour_minutes,
            labour_rate_cents_per_hour=args.labour_rate_cents_per_hour,
            downtime_minutes=args.downtime_minutes,
            actor=args.actor,
        )
    )


def _add_schedule_ops(subparsers: SubParsers) -> None:
    generate = subparsers.add_parser(
        "generate-due-work", help="raise preventive work for due schedules"
    )
    generate.add_argument("--on", required=True, help="ISO date")
    generate.add_argument("--code-prefix", required=True)
    generate.set_defaults(
        handler=lambda store, reg, args: {
            "created": generate_due_work_orders(
                store, reg, on_date=args.on, code_prefix=args.code_prefix, actor=args.actor
            )
        }
    )
    escalate = subparsers.add_parser(
        "escalate-work-orders", help="raise priority on overdue open work"
    )
    escalate.add_argument("--on", required=True, help="ISO date")
    escalate.set_defaults(
        handler=lambda store, reg, args: {
            "raised": escalate_overdue_work_orders(store, reg, on_date=args.on, actor=args.actor)
        }
    )
    complete = subparsers.add_parser("complete-schedule", help="mark preventive work done")
    complete.add_argument("--schedule-id", type=int, required=True)
    complete.add_argument("--done-on", required=True, help="ISO date")
    complete.set_defaults(
        handler=lambda store, reg, args: complete_schedule(
            store, reg, args.schedule_id, done_on=args.done_on, actor=args.actor
        )
    )
    overdue = subparsers.add_parser("overdue-schedules", help="schedules past due")
    overdue.add_argument("--on", required=True, help="ISO date")
    overdue.set_defaults(
        handler=lambda store, reg, args: {"schedules": overdue_schedules(store, args.on)}
    )


def _add_spare_ops(subparsers: SubParsers) -> None:
    receive = subparsers.add_parser("receive-spare", help="receive spare stock, blended cost")
    receive.add_argument("--code", required=True, help="movement code")
    receive.add_argument("--spare-part-id", type=int, required=True)
    receive.add_argument("--qty", type=int, required=True)
    receive.add_argument("--unit-cost-cents", type=int, required=True)
    receive.add_argument("--occurred-on", required=True, help="ISO date")
    receive.add_argument("--reference", default="")
    receive.set_defaults(
        handler=lambda store, reg, args: receive_spare(
            store,
            reg,
            code=args.code,
            spare_part_id=args.spare_part_id,
            qty=args.qty,
            unit_cost_cents=args.unit_cost_cents,
            occurred_on=args.occurred_on,
            reference=args.reference,
            actor=args.actor,
        )
    )
    issue = subparsers.add_parser("issue-spare", help="issue spares to a work order")
    issue.add_argument("--code", required=True, help="part line code")
    issue.add_argument("--work-order-id", type=int, required=True)
    issue.add_argument("--spare-part-id", type=int, required=True)
    issue.add_argument("--qty", type=int, required=True)
    issue.add_argument("--issued-on", required=True, help="ISO date")
    issue.set_defaults(
        handler=lambda store, reg, args: issue_spare(
            store,
            reg,
            code=args.code,
            work_order_id=args.work_order_id,
            spare_part_id=args.spare_part_id,
            qty=args.qty,
            issued_on=args.issued_on,
            actor=args.actor,
        )
    )
    returned = subparsers.add_parser("return-spare", help="return unused spares to stock")
    returned.add_argument("--line-id", type=int, required=True)
    returned.add_argument("--code", required=True, help="movement code")
    returned.add_argument("--qty", type=int, required=True)
    returned.add_argument("--returned-on", required=True, help="ISO date")
    returned.set_defaults(
        handler=lambda store, reg, args: return_spare(
            store,
            reg,
            args.line_id,
            code=args.code,
            qty=args.qty,
            returned_on=args.returned_on,
            actor=args.actor,
        )
    )
    adjust = subparsers.add_parser("adjust-spare", help="stocktake correction or write-off")
    adjust.add_argument("--code", required=True, help="movement code")
    adjust.add_argument("--spare-part-id", type=int, required=True)
    adjust.add_argument("--qty-delta", type=int, required=True)
    adjust.add_argument("--occurred-on", required=True, help="ISO date")
    adjust.add_argument("--kind", default="adjustment")
    adjust.add_argument("--reference", default="")
    adjust.set_defaults(
        handler=lambda store, reg, args: adjust_spare_stock(
            store,
            reg,
            code=args.code,
            spare_part_id=args.spare_part_id,
            qty_delta=args.qty_delta,
            occurred_on=args.occurred_on,
            kind=args.kind,
            reference=args.reference,
            actor=args.actor,
        )
    )


def _add_downtime_ops(subparsers: SubParsers) -> None:
    record = subparsers.add_parser("record-downtime", help="record a downtime event")
    record.add_argument("--code", required=True)
    record.add_argument("--equipment-id", type=int, required=True)
    record.add_argument("--work-order-id", type=int, default=None)
    record.add_argument("--kind", default="unplanned")
    record.add_argument("--cause", default="other")
    record.add_argument("--occurred-on", required=True, help="ISO date")
    record.add_argument("--start-minute", type=int, default=0)
    record.add_argument("--duration-minutes", type=int, required=True)
    record.add_argument("--planned-minutes", type=int, default=0)
    record.add_argument("--lost-kg", type=int, default=0)
    record.set_defaults(
        handler=lambda store, reg, args: record_downtime(
            store,
            reg,
            {
                "code": args.code,
                "equipment_id": args.equipment_id,
                "work_order_id": args.work_order_id,
                "kind": args.kind,
                "cause": args.cause,
                "occurred_on": args.occurred_on,
                "start_minute": args.start_minute,
                "duration_minutes": args.duration_minutes,
                "planned_minutes": args.planned_minutes,
                "lost_kg": args.lost_kg,
            },
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-downtime", help="verify a downtime event")
    verify.add_argument("--event-id", type=int, required=True)
    verify.set_defaults(
        handler=lambda store, reg, args: verify_downtime(
            store, reg, args.event_id, actor=args.actor
        )
    )


def _add_maintenance_reports(subparsers: SubParsers) -> None:
    low = subparsers.add_parser("low-stock", help="spares at or below reorder point")
    low.set_defaults(handler=lambda store, reg, args: {"parts": low_stock_report(store)})
    availability = subparsers.add_parser("availability-report", help="availability by equipment")
    availability.set_defaults(
        handler=lambda store, reg, args: {"equipment": availability_by_equipment(store)}
    )
    overdue = subparsers.add_parser("overdue-work-orders", help="open work past due")
    overdue.add_argument("--on", required=True, help="ISO date")
    overdue.set_defaults(
        handler=lambda store, reg, args: {"work_orders": overdue_work_orders(store, args.on)}
    )
    report = subparsers.add_parser("maintenance-report", help="maintenance summary for a date")
    report.add_argument("--on", required=True, help="ISO date")
    report.set_defaults(handler=lambda store, reg, args: maintenance_summary(store, args.on))


def add_maintenance_commands(subparsers: SubParsers) -> None:
    """Register maintenance domain commands on the parser."""
    _add_open_work_order(subparsers)
    _add_work_order_moves(subparsers)
    _add_schedule_ops(subparsers)
    _add_spare_ops(subparsers)
    _add_downtime_ops(subparsers)
    _add_maintenance_reports(subparsers)
