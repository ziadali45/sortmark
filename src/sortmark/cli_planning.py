"""Production planning CLI commands.

Entity groups (``cli_common``) cover record CRUD for plans, plan
lines, capacities, forecasts, availability, reservations,
downtime windows and variance reviews; the commands here run the
gated domain operations on top, so nothing in
:mod:`sortmark.planning` or :mod:`sortmark.planning_reports` is
library-only. Every handler returns JSON-serialisable data and
records ``--actor`` in the audit log through the domain
functions. Write commands need ``planning.write``; the report
and blocker listings need ``report.view``.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.planning import (
    assert_plan_line_editable,
    freeze_plan,
    plan_blockers,
    refresh_line_capacity,
)
from sortmark.planning_reports import (
    approve_downtime_window,
    complete_plan,
    confirm_availability,
    forecast_accuracy,
    line_utilisation,
    material_coverage,
    open_variance_reviews,
    plan_summary,
    raise_variance_review,
    record_actual,
    reserve_capacity,
    score_forecast,
    sweep_reservations,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store

PLANNING_COMMAND_PERMISSIONS = {
    "plan-blockers": "report.view",
    "freeze-plan": "planning.write",
    "plan-line-editable": "report.view",
    "refresh-line-capacity": "planning.write",
    "reserve-capacity": "planning.write",
    "record-plan-actual": "planning.write",
    "raise-variance-review": "planning.write",
    "score-forecast": "planning.write",
    "confirm-availability": "planning.write",
    "approve-downtime-window": "planning.write",
    "complete-plan": "planning.write",
    "sweep-reservations": "planning.write",
    "planning-report": "report.view",
}


def _blockers(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return {"blockers": list(plan_blockers(store, reg, args.plan_id))}


def _editable(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> object:
    return assert_plan_line_editable(store, reg, args.plan_line_id, on_date=args.on)


def _actual(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> object:
    return record_actual(
        store,
        reg,
        args.plan_line_id,
        actual_kg=args.actual_kg,
        on_date=args.on,
        complete=args.complete,
        actor=args.actor,
    )


def _review(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return {
        "review": raise_variance_review(
            store,
            reg,
            args.plan_line_id,
            code=args.code,
            reviewed_on=args.reviewed_on,
            cause=args.cause,
            action=args.action,
            actor=args.actor,
        )
    }


def _sweep(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> object:
    return sweep_reservations(store, reg, on_date=args.on, actor=args.actor)


def _planning_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "plans": plan_summary(store),
        "line_utilisation": line_utilisation(store),
        "forecast_accuracy": forecast_accuracy(store),
        "open_variance_reviews": open_variance_reviews(store),
        "material_coverage": material_coverage(store),
    }


def add_planning_commands(subparsers: SubParsers) -> None:
    """Register planning domain commands on the parser."""
    add_domain_command(
        subparsers,
        "freeze-plan",
        "freeze a feasible draft plan",
        (
            CommandArg("--plan-id", kind=int, required=True),
            CommandArg("--frozen-on", required=True, help_text="ISO date"),
        ),
        id_handler(freeze_plan, "plan_id", "frozen_on"),
    )
    add_domain_command(
        subparsers,
        "plan-blockers",
        "list why a plan cannot freeze",
        (CommandArg("--plan-id", kind=int, required=True),),
        _blockers,
    )
    add_domain_command(
        subparsers,
        "plan-line-editable",
        "check a plan line against the freeze window",
        (
            CommandArg("--plan-line-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date"),
        ),
        _editable,
    )
    add_domain_command(
        subparsers,
        "refresh-line-capacity",
        "recompute capacity utilisation",
        (CommandArg("--capacity-id", kind=int, required=True),),
        id_handler(refresh_line_capacity, "capacity_id"),
    )
    add_domain_command(
        subparsers,
        "reserve-capacity",
        "hold line minutes for a plan line",
        (
            CommandArg("--code", required=True),
            CommandArg("--plan-line-id", kind=int, required=True),
            CommandArg("--reserved-minutes", kind=int, required=True),
            CommandArg("--reserved-kg", kind=int, required=True),
            CommandArg("--starts-on", required=True, help_text="ISO date"),
            CommandArg("--ends-on", required=True, help_text="ISO date"),
            CommandArg("--capacity-id", kind=int),
        ),
        call_handler(
            reserve_capacity,
            "code",
            "plan_line_id",
            "reserved_minutes",
            "reserved_kg",
            "starts_on",
            "ends_on",
            "capacity_id",
        ),
    )
    add_domain_command(
        subparsers,
        "record-plan-actual",
        "record actual kg against a plan line",
        (
            CommandArg("--plan-line-id", kind=int, required=True),
            CommandArg("--actual-kg", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date"),
            CommandArg("--complete", store_true=True),
        ),
        _actual,
    )
    add_domain_command(
        subparsers,
        "raise-variance-review",
        "open a review if variance breaches threshold",
        (
            CommandArg("--plan-line-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--reviewed-on", required=True, help_text="ISO date"),
            CommandArg("--cause", default="other"),
            CommandArg("--action", default=""),
        ),
        _review,
    )
    add_domain_command(
        subparsers,
        "score-forecast",
        "score a published forecast",
        (
            CommandArg("--forecast-id", kind=int, required=True),
            CommandArg("--actual-kg", kind=int, required=True),
        ),
        id_handler(score_forecast, "forecast_id", "actual_kg"),
    )
    add_domain_command(
        subparsers,
        "confirm-availability",
        "confirm material availability",
        (CommandArg("--availability-id", kind=int, required=True),),
        id_handler(confirm_availability, "availability_id"),
    )
    add_domain_command(
        subparsers,
        "approve-downtime-window",
        "approve a planned downtime window",
        (CommandArg("--window-id", kind=int, required=True),),
        id_handler(approve_downtime_window, "window_id"),
    )
    add_domain_command(
        subparsers,
        "complete-plan",
        "complete a settled plan",
        (CommandArg("--plan-id", kind=int, required=True),),
        id_handler(complete_plan, "plan_id"),
    )
    add_domain_command(
        subparsers,
        "sweep-reservations",
        "expire stale held reservations",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _sweep,
    )
    add_domain_command(
        subparsers,
        "planning-report",
        "plan versus actual report",
        (),
        _planning_report,
    )
