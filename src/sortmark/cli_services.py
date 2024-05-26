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

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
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
    "complete-facility-inspection": "services.write",
    "loan-key": "services.write",
    "return-key": "services.write",
    "report-key-lost": "services.write",
    "issue-uniform": "services.write",
    "return-uniform": "services.write",
    "sweep-services": "services.write",
    "services-report": "report.view",
}


def _add_generate_due_visits(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "generate-due-visits",
        "generate due service visits",
        (
            CommandArg("--schedule-id", kind=int, required=True),
            CommandArg("--through-on", required=True, help_text="ISO date"),
            CommandArg("--code-prefix", required=True),
        ),
        id_handler(generate_due_visits, "schedule_id", "through_on", "code_prefix"),
    )


def _add_visit_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "complete-visit",
        "complete a service visit",
        (
            CommandArg("--visit-id", kind=int, required=True),
            CommandArg("--visited-on", required=True, help_text="ISO date"),
            CommandArg("--tasks-done", kind=int, required=True),
            CommandArg("--collected-kg", kind=int, default=0),
        ),
        id_handler(complete_visit, "visit_id", "visited_on", "tasks_done", "collected_kg"),
    )
    add_domain_command(
        subparsers,
        "miss-visit",
        "mark a service visit missed",
        (
            CommandArg("--visit-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(mark_visit_missed, "visit_id", "on_date"),
    )


def _add_patrol_inspection_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "complete-patrol",
        "complete a security patrol",
        (
            CommandArg("--patrol-id", kind=int, required=True),
            CommandArg("--checkpoints-hit", kind=int, required=True),
        ),
        id_handler(complete_patrol, "patrol_id", "checkpoints_hit"),
    )
    add_domain_command(
        subparsers,
        "complete-facility-inspection",
        "complete a facility inspection",
        (
            CommandArg("--inspection-id", kind=int, required=True),
            CommandArg("--checks-passed", kind=int, required=True),
        ),
        id_handler(complete_inspection, "inspection_id", "checks_passed"),
    )


def _add_key_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "loan-key",
        "loan a site key copy",
        (
            CommandArg("--key-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--holder-name", required=True),
            CommandArg("--loaned-on", required=True, help_text="ISO date"),
            CommandArg("--due-back-on", required=True, help_text="ISO date"),
            CommandArg("--party-id", kind=int),
        ),
        id_handler(
            loan_key, "key_id", "code", "holder_name", "loaned_on", "due_back_on", "party_id"
        ),
    )
    add_domain_command(
        subparsers,
        "return-key",
        "return a loaned key copy",
        (
            CommandArg("--loan-id", kind=int, required=True),
            CommandArg("--returned-on", required=True, help_text="ISO date"),
        ),
        id_handler(return_key, "loan_id", "returned_on"),
    )
    add_domain_command(
        subparsers,
        "report-key-lost",
        "write off a loaned key copy",
        (CommandArg("--loan-id", kind=int, required=True),),
        id_handler(report_key_lost, "loan_id"),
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
