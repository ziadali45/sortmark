"""Site services CLI commands: visits, patrols, keys, uniforms.

Entity groups (``cli_common``) cover record CRUD for schedules,
visits, patrols, keys, loans, uniform items and issues and
inspections; the commands here run the gated domain operations on
top, so nothing in :mod:`sortmark.services` or
:mod:`sortmark.services_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the audit
log through the domain functions. Write commands need the
``services.write`` permission; the combined report is a read.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
from sortmark.services import (
    complete_inspection,
    complete_patrol,
    complete_visit,
    generate_due_visits,
    mark_visit_missed,
)
from sortmark.services_reports import (
    inspection_summary,
    issue_uniform,
    loan_key,
    overdue_key_loans,
    overdue_visits,
    patrol_coverage_summary,
    report_key_lost,
    return_key,
    return_uniform,
    schedule_performance,
    service_credit_totals,
    sweep_services,
    uniform_balances,
)

SERVICES_COMMAND_PERMISSIONS = {
    "generate-due-visits": "services.write",
    "complete-visit": "services.write",
    "miss-visit": "services.write",
    "complete-patrol": "services.write",
    "complete-inspection": "services.write",
    "loan-key": "services.write",
    "return-key": "services.write",
    "report-key-lost": "services.write",
    "issue-uniform": "services.write",
    "return-uniform": "services.write",
    "sweep-services": "services.write",
    "services-report": "report.view",
}


def _add_generate_due_visits(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("generate-due-visits", help="generate due service visits")
    cmd.add_argument("--schedule-id", type=int, required=True)
    cmd.add_argument("--through-on", required=True, help="ISO date")
    cmd.add_argument("--code-prefix", required=True)
    cmd.set_defaults(
        handler=lambda store, reg, args: generate_due_visits(
            store,
            reg,
            args.schedule_id,
            through_on=args.through_on,
            code_prefix=args.code_prefix,
            actor=args.actor,
        )
    )


def _add_visit_ops(subparsers: SubParsers) -> None:
    complete = subparsers.add_parser("complete-visit", help="complete a service visit")
    complete.add_argument("--visit-id", type=int, required=True)
    complete.add_argument("--visited-on", required=True, help="ISO date")
    complete.add_argument("--tasks-done", type=int, required=True)
    complete.add_argument("--collected-kg", type=int, default=0)
    complete.set_defaults(
        handler=lambda store, reg, args: complete_visit(
            store,
            reg,
            args.visit_id,
            visited_on=args.visited_on,
            tasks_done=args.tasks_done,
            collected_kg=args.collected_kg,
            actor=args.actor,
        )
    )
    miss = subparsers.add_parser("miss-visit", help="mark a service visit missed")
    miss.add_argument("--visit-id", type=int, required=True)
    miss.add_argument("--on", required=True, help="ISO date")
    miss.set_defaults(
        handler=lambda store, reg, args: mark_visit_missed(
            store, reg, args.visit_id, on_date=args.on, actor=args.actor
        )
    )


def _add_patrol_inspection_ops(subparsers: SubParsers) -> None:
    patrol = subparsers.add_parser("complete-patrol", help="complete a security patrol")
    patrol.add_argument("--patrol-id", type=int, required=True)
    patrol.add_argument("--checkpoints-hit", type=int, required=True)
    patrol.set_defaults(
        handler=lambda store, reg, args: complete_patrol(
            store, reg, args.patrol_id, checkpoints_hit=args.checkpoints_hit, actor=args.actor
        )
    )
    inspection = subparsers.add_parser(
        "complete-inspection", help="complete a facility inspection"
    )
    inspection.add_argument("--inspection-id", type=int, required=True)
    inspection.add_argument("--checks-passed", type=int, required=True)
    inspection.set_defaults(
        handler=lambda store, reg, args: complete_inspection(
            store, reg, args.inspection_id, checks_passed=args.checks_passed, actor=args.actor
        )
    )


def _add_key_ops(subparsers: SubParsers) -> None:
    loan = subparsers.add_parser("loan-key", help="loan a site key copy")
    loan.add_argument("--key-id", type=int, required=True)
    loan.add_argument("--code", required=True)
    loan.add_argument("--holder-name", required=True)
    loan.add_argument("--loaned-on", required=True, help="ISO date")
    loan.add_argument("--due-back-on", required=True, help="ISO date")
    loan.add_argument("--party-id", type=int, default=None)
    loan.set_defaults(
        handler=lambda store, reg, args: loan_key(
            store,
            reg,
            args.key_id,
            code=args.code,
            holder_name=args.holder_name,
            loaned_on=args.loaned_on,
            due_back_on=args.due_back_on,
            party_id=args.party_id,
            actor=args.actor,
        )
    )
    returned = subparsers.add_parser("return-key", help="return a loaned key copy")
    returned.add_argument("--loan-id", type=int, required=True)
    returned.add_argument("--returned-on", required=True, help="ISO date")
    returned.set_defaults(
        handler=lambda store, reg, args: return_key(
            store, reg, args.loan_id, returned_on=args.returned_on, actor=args.actor
        )
    )
    lost = subparsers.add_parser("report-key-lost", help="write off a loaned key copy")
    lost.add_argument("--loan-id", type=int, required=True)
    lost.set_defaults(
        handler=lambda store, reg, args: report_key_lost(
            store, reg, args.loan_id, actor=args.actor
        )
    )


def _add_uniform_ops(subparsers: SubParsers) -> None:
    issue = subparsers.add_parser("issue-uniform", help="issue uniforms from stock")
    issue.add_argument("--item-id", type=int, required=True)
    issue.add_argument("--code", required=True)
    issue.add_argument("--holder-name", required=True)
    issue.add_argument("--quantity", type=int, required=True)
    issue.add_argument("--issued-on", required=True, help="ISO date")
    issue.set_defaults(
        handler=lambda store, reg, args: issue_uniform(
            store,
            reg,
            args.item_id,
            code=args.code,
            holder_name=args.holder_name,
            quantity=args.quantity,
            issued_on=args.issued_on,
            actor=args.actor,
        )
    )
    returned = subparsers.add_parser("return-uniform", help="return uniforms to stock")
    returned.add_argument("--issue-id", type=int, required=True)
    returned.add_argument("--quantity", type=int, required=True)
    returned.add_argument("--returned-on", required=True, help="ISO date")
    returned.set_defaults(
        handler=lambda store, reg, args: return_uniform(
            store,
            reg,
            args.issue_id,
            quantity=args.quantity,
            returned_on=args.returned_on,
            actor=args.actor,
        )
    )


def _add_sweep_and_report(subparsers: SubParsers) -> None:
    sweep = subparsers.add_parser("sweep-services", help="mark visits missed past grace")
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: sweep_services(
            store, reg, on_date=args.on, actor=args.actor
        )
    )
    report = subparsers.add_parser("services-report", help="site services report")
    report.add_argument("--on", required=True, help="ISO date for overdue rows")
    report.set_defaults(
        handler=lambda store, reg, args: {
            "schedule_performance": schedule_performance(store, reg),
            "service_credits": service_credit_totals(store, reg),
            "overdue_visits": overdue_visits(store, reg, on_date=args.on),
            "overdue_key_loans": overdue_key_loans(store, reg, on_date=args.on),
            "patrol_coverage": patrol_coverage_summary(store, reg),
            "uniform_balances": uniform_balances(store, reg),
            "inspections": inspection_summary(store, reg),
        }
    )


def add_services_commands(subparsers: SubParsers) -> None:
    """Register site services domain commands on the parser."""
    _add_generate_due_visits(subparsers)
    _add_visit_ops(subparsers)
    _add_patrol_inspection_ops(subparsers)
    _add_key_ops(subparsers)
    _add_uniform_ops(subparsers)
    _add_sweep_and_report(subparsers)
