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

from sortmark.cli_common import SubParsers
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


def _add_freeze_plan(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("freeze-plan", help="freeze a feasible draft plan")
    cmd.add_argument("--plan-id", type=int, required=True)
    cmd.add_argument("--frozen-on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: freeze_plan(
            store, reg, args.plan_id, frozen_on=args.frozen_on, actor=args.actor
        )
    )
    blockers = subparsers.add_parser(
        "plan-blockers", help="list why a plan cannot freeze"
    )
    blockers.add_argument("--plan-id", type=int, required=True)
    blockers.set_defaults(
        handler=lambda store, reg, args: {
            "blockers": list(plan_blockers(store, reg, args.plan_id))
        }
    )
    editable = subparsers.add_parser(
        "plan-line-editable", help="check a plan line against the freeze window"
    )
    editable.add_argument("--plan-line-id", type=int, required=True)
    editable.add_argument("--on", required=True, help="ISO date")
    editable.set_defaults(
        handler=lambda store, reg, args: assert_plan_line_editable(
            store, reg, args.plan_line_id, on_date=args.on
        )
    )


def _add_capacity_ops(subparsers: SubParsers) -> None:
    refresh = subparsers.add_parser(
        "refresh-line-capacity", help="recompute capacity utilisation"
    )
    refresh.add_argument("--capacity-id", type=int, required=True)
    refresh.set_defaults(
        handler=lambda store, reg, args: refresh_line_capacity(
            store, reg, args.capacity_id, actor=args.actor
        )
    )
    reserve = subparsers.add_parser(
        "reserve-capacity", help="hold line minutes for a plan line"
    )
    reserve.add_argument("--code", required=True)
    reserve.add_argument("--plan-line-id", type=int, required=True)
    reserve.add_argument("--reserved-minutes", type=int, required=True)
    reserve.add_argument("--reserved-kg", type=int, required=True)
    reserve.add_argument("--starts-on", required=True, help="ISO date")
    reserve.add_argument("--ends-on", required=True, help="ISO date")
    reserve.add_argument("--capacity-id", type=int, default=None)
    reserve.set_defaults(
        handler=lambda store, reg, args: reserve_capacity(
            store,
            reg,
            code=args.code,
            plan_line_id=args.plan_line_id,
            reserved_minutes=args.reserved_minutes,
            reserved_kg=args.reserved_kg,
            starts_on=args.starts_on,
            ends_on=args.ends_on,
            capacity_id=args.capacity_id,
            actor=args.actor,
        )
    )


def _add_actual_ops(subparsers: SubParsers) -> None:
    actual = subparsers.add_parser(
        "record-plan-actual", help="record actual kg against a plan line"
    )
    actual.add_argument("--plan-line-id", type=int, required=True)
    actual.add_argument("--actual-kg", type=int, required=True)
    actual.add_argument("--on", required=True, help="ISO date")
    actual.add_argument("--complete", action="store_true")
    actual.set_defaults(
        handler=lambda store, reg, args: record_actual(
            store,
            reg,
            args.plan_line_id,
            actual_kg=args.actual_kg,
            on_date=args.on,
            complete=args.complete,
            actor=args.actor,
        )
    )
    review = subparsers.add_parser(
        "raise-variance-review", help="open a review if variance breaches threshold"
    )
    review.add_argument("--plan-line-id", type=int, required=True)
    review.add_argument("--code", required=True)
    review.add_argument("--reviewed-on", required=True, help="ISO date")
    review.add_argument("--cause", default="other")
    review.add_argument("--action", default="")
    review.set_defaults(
        handler=lambda store, reg, args: {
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
    )


def _add_forecast_ops(subparsers: SubParsers) -> None:
    score = subparsers.add_parser("score-forecast", help="score a published forecast")
    score.add_argument("--forecast-id", type=int, required=True)
    score.add_argument("--actual-kg", type=int, required=True)
    score.set_defaults(
        handler=lambda store, reg, args: score_forecast(
            store, reg, args.forecast_id, actual_kg=args.actual_kg, actor=args.actor
        )
    )
    confirm = subparsers.add_parser(
        "confirm-availability", help="confirm material availability"
    )
    confirm.add_argument("--availability-id", type=int, required=True)
    confirm.set_defaults(
        handler=lambda store, reg, args: confirm_availability(
            store, reg, args.availability_id, actor=args.actor
        )
    )
    approve = subparsers.add_parser(
        "approve-downtime-window", help="approve a planned downtime window"
    )
    approve.add_argument("--window-id", type=int, required=True)
    approve.set_defaults(
        handler=lambda store, reg, args: approve_downtime_window(
            store, reg, args.window_id, actor=args.actor
        )
    )


def _add_close_ops(subparsers: SubParsers) -> None:
    complete = subparsers.add_parser("complete-plan", help="complete a settled plan")
    complete.add_argument("--plan-id", type=int, required=True)
    complete.set_defaults(
        handler=lambda store, reg, args: complete_plan(
            store, reg, args.plan_id, actor=args.actor
        )
    )
    sweep = subparsers.add_parser(
        "sweep-reservations", help="expire stale held reservations"
    )
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: sweep_reservations(
            store, reg, on_date=args.on, actor=args.actor
        )
    )


def _add_planning_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("planning-report", help="plan versus actual report")
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "plans": plan_summary(store),
            "line_utilisation": line_utilisation(store),
            "forecast_accuracy": forecast_accuracy(store),
            "open_variance_reviews": open_variance_reviews(store),
            "material_coverage": material_coverage(store),
        }
    )


def add_planning_commands(subparsers: SubParsers) -> None:
    """Register planning domain commands on the parser."""
    _add_freeze_plan(subparsers)
    _add_capacity_ops(subparsers)
    _add_actual_ops(subparsers)
    _add_forecast_ops(subparsers)
    _add_close_ops(subparsers)
    _add_planning_report(subparsers)
