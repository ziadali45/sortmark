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

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)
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
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _add_open_work_order(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "open-work-order",
        "open work with a priority due date",
        (
            CommandArg("--code", required=True),
            CommandArg("--equipment-id", kind=int, required=True),
            CommandArg("--title", required=True),
            CommandArg("--kind", default="corrective"),
            CommandArg("--priority", default="normal"),
            CommandArg("--assigned-user-id", kind=int),
            CommandArg("--schedule-id", kind=int),
            CommandArg("--opened-on", required=True, help_text="ISO date"),
            CommandArg("--due-on", help_text="ISO date; default from priority"),
            CommandArg("--estimated-minutes", kind=int, default=0),
        ),
        values_handler(
            open_work_order,
            "code",
            "equipment_id",
            "title",
            "kind",
            "priority",
            "assigned_user_id",
            "schedule_id",
            "opened_on",
            "due_on",
            "estimated_minutes",
        ),
    )


def _add_work_order_moves(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "start-work-order",
        "start work; kit to maintenance",
        (CommandArg("--work-order-id", kind=int, required=True),),
        id_handler(start_work_order, "work_order_id"),
    )
    add_domain_command(
        subparsers,
        "hold-work-order",
        "park work on hold",
        (CommandArg("--work-order-id", kind=int, required=True),),
        id_handler(hold_work_order, "work_order_id"),
    )
    add_domain_command(
        subparsers,
        "resume-work-order",
        "resume held work",
        (CommandArg("--work-order-id", kind=int, required=True),),
        id_handler(resume_work_order, "work_order_id"),
    )
    add_domain_command(
        subparsers,
        "cancel-work-order",
        "cancel work, release kit",
        (
            CommandArg("--work-order-id", kind=int, required=True),
            CommandArg("--closed-on", default="", help_text="ISO date"),
        ),
        id_handler(cancel_work_order, "work_order_id", "closed_on"),
    )
    add_domain_command(
        subparsers,
        "complete-work-order",
        "complete work with costing",
        (
            CommandArg("--work-order-id", kind=int, required=True),
            CommandArg("--closed-on", required=True, help_text="ISO date"),
            CommandArg("--labour-minutes", kind=int),
            CommandArg("--labour-rate-cents-per-hour", kind=int),
            CommandArg("--downtime-minutes", kind=int),
        ),
        id_handler(
            complete_work_order,
            "work_order_id",
            "closed_on",
            "labour_minutes",
            "labour_rate_cents_per_hour",
            "downtime_minutes",
        ),
    )


def _generate_due_work(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "created": generate_due_work_orders(
            store, registry, on_date=args.on_date, code_prefix=args.code_prefix, actor=args.actor
        )
    }


def _escalate_work_orders(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "raised": escalate_overdue_work_orders(
            store, registry, on_date=args.on_date, actor=args.actor
        )
    }


def _overdue_schedules(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"schedules": overdue_schedules(store, args.on_date)}


def _add_schedule_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "generate-due-work",
        "raise preventive work for due schedules",
        (
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
            CommandArg("--code-prefix", required=True),
        ),
        _generate_due_work,
    )
    add_domain_command(
        subparsers,
        "escalate-work-orders",
        "raise priority on overdue open work",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _escalate_work_orders,
    )
    add_domain_command(
        subparsers,
        "complete-schedule",
        "mark preventive work done",
        (
            CommandArg("--schedule-id", kind=int, required=True),
            CommandArg("--done-on", required=True, help_text="ISO date"),
        ),
        id_handler(complete_schedule, "schedule_id", "done_on"),
    )
    add_domain_command(
        subparsers,
        "overdue-schedules",
        "schedules past due",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _overdue_schedules,
    )


def _add_spare_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "receive-spare",
        "receive spare stock, blended cost",
        (
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--unit-cost-cents", kind=int, required=True),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--reference", default=""),
        ),
        call_handler(
            receive_spare,
            "code",
            "spare_part_id",
            "qty",
            "unit_cost_cents",
            "occurred_on",
            "reference",
        ),
    )
    add_domain_command(
        subparsers,
        "issue-spare",
        "issue spares to a work order",
        (
            CommandArg("--code", required=True, help_text="part line code"),
            CommandArg("--work-order-id", kind=int, required=True),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
        ),
        call_handler(issue_spare, "code", "work_order_id", "spare_part_id", "qty", "issued_on"),
    )
    add_domain_command(
        subparsers,
        "return-spare",
        "return unused spares to stock",
        (
            CommandArg("--line-id", kind=int, required=True),
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--returned-on", required=True, help_text="ISO date"),
        ),
        id_handler(return_spare, "line_id", "code", "qty", "returned_on"),
    )
    add_domain_command(
        subparsers,
        "adjust-spare",
        "stocktake correction or write-off",
        (
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty-delta", kind=int, required=True),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--kind", default="adjustment"),
            CommandArg("--reference", default=""),
        ),
        call_handler(
            adjust_spare_stock,
            "code",
            "spare_part_id",
            "qty_delta",
            "occurred_on",
            "kind",
            "reference",
        ),
    )


def _add_downtime_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "record-downtime",
        "record a downtime event",
        (
            CommandArg("--code", required=True),
            CommandArg("--equipment-id", kind=int, required=True),
            CommandArg("--work-order-id", kind=int),
            CommandArg("--kind", default="unplanned"),
            CommandArg("--cause", default="other"),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--start-minute", kind=int, default=0),
            CommandArg("--duration-minutes", kind=int, required=True),
            CommandArg("--planned-minutes", kind=int, default=0),
            CommandArg("--lost-kg", kind=int, default=0),
        ),
        values_handler(
            record_downtime,
            "code",
            "equipment_id",
            "work_order_id",
            "kind",
            "cause",
            "occurred_on",
            "start_minute",
            "duration_minutes",
            "planned_minutes",
            "lost_kg",
        ),
    )
    add_domain_command(
        subparsers,
        "verify-downtime",
        "verify a downtime event",
        (CommandArg("--event-id", kind=int, required=True),),
        id_handler(verify_downtime, "event_id"),
    )


def _low_stock(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return {"parts": low_stock_report(store)}


def _availability(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"equipment": availability_by_equipment(store)}


def _overdue_work_orders(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"work_orders": overdue_work_orders(store, args.on_date)}


def _maintenance_report(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return maintenance_summary(store, args.on_date)


def _add_maintenance_reports(subparsers: SubParsers) -> None:
    add_domain_command(subparsers, "low-stock", "spares at or below reorder point", (), _low_stock)
    add_domain_command(
        subparsers, "availability-report", "availability by equipment", (), _availability
    )
    add_domain_command(
        subparsers,
        "overdue-work-orders",
        "open work past due",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _overdue_work_orders,
    )
    add_domain_command(
        subparsers,
        "maintenance-report",
        "maintenance summary for a date",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _maintenance_report,
    )


def add_maintenance_commands(subparsers: SubParsers) -> None:
    """Register maintenance domain commands on the parser."""
    _add_open_work_order(subparsers)
    _add_work_order_moves(subparsers)
    _add_schedule_ops(subparsers)
    _add_spare_ops(subparsers)
    _add_downtime_ops(subparsers)
    _add_maintenance_reports(subparsers)
