"""Inbound quality CLI commands.

Entity groups cover record CRUD for the six inbound entities; these
commands run the scorecard, audit, finding, appeal and sampling
rules and reports, so no inbound logic is library-only. Handlers
return JSON-serialisable data and record ``--actor`` through the
domain functions.
"""

from __future__ import annotations

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)
from sortmark.cli_sampling import add_sampling_commands as _add_sampling_commands
from sortmark.inbound_audits import (
    acknowledge_finding,
    cancel_audit,
    close_finding,
    complete_audit,
    correct_finding,
    escalate_finding,
    raise_finding,
    start_audit,
    verify_finding,
)
from sortmark.inbound_quality import (
    build_scorecard,
    decide_appeal,
    lodge_appeal,
    publish_scorecard,
    review_appeal,
    withdraw_appeal,
)
from sortmark.inbound_reports import (
    appeal_outcomes,
    contamination_trend,
    findings_summary,
    published_scorecards,
    sampling_compliance,
    supplier_quality,
)


def _add_scorecard_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "build-scorecard",
        "build a supplier scorecard",
        (
            CommandArg("--code", required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--material-id", kind=int),
            CommandArg("--period-start", required=True, help_text="ISO date"),
            CommandArg("--period-end", required=True, help_text="ISO date"),
        ),
        call_handler(
            build_scorecard,
            "code",
            "party_id",
            "facility_id",
            "material_id",
            "period_start",
            "period_end",
        ),
    )
    add_domain_command(
        subparsers,
        "publish-scorecard",
        "publish a draft scorecard",
        (CommandArg("--scorecard-id", kind=int, required=True),),
        id_handler(publish_scorecard, "scorecard_id"),
    )


def _add_audit_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "start-audit",
        "start a scheduled contamination audit",
        (
            CommandArg("--audit-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(start_audit, "audit_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "complete-audit",
        "complete an audit with no open critical findings",
        (
            CommandArg("--audit-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(complete_audit, "audit_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "cancel-audit",
        "cancel a contamination audit",
        (CommandArg("--audit-id", kind=int, required=True),),
        id_handler(cancel_audit, "audit_id"),
    )
    add_domain_command(
        subparsers,
        "raise-finding",
        "raise an audit finding",
        (
            CommandArg("--code", required=True),
            CommandArg("--audit-id", kind=int, required=True),
            CommandArg("--load-id", kind=int),
            CommandArg("--sample-id", kind=int),
            CommandArg("--category", required=True),
            CommandArg("--severity", default="minor"),
            CommandArg("--title", required=True),
            CommandArg("--due-on", required=True, help_text="ISO date"),
        ),
        values_handler(
            raise_finding,
            "code",
            "audit_id",
            "load_id",
            "sample_id",
            "category",
            "severity",
            "title",
            "due_on",
        ),
    )


def _add_finding_commands(subparsers: SubParsers) -> None:
    for name, func, help_text in (
        ("acknowledge-finding", acknowledge_finding, "acknowledge an audit finding"),
        ("escalate-finding", escalate_finding, "escalate an audit finding"),
        ("verify-finding", verify_finding, "verify a corrected audit finding"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--finding-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(
                store, reg, args.finding_id, actor=args.actor
            )
        )
    correct = subparsers.add_parser("correct-finding", help="record corrective action")
    correct.add_argument("--finding-id", type=int, required=True)
    correct.add_argument("--corrective-action", required=True)
    correct.set_defaults(
        handler=lambda store, reg, args: correct_finding(
            store,
            reg,
            args.finding_id,
            corrective_action=args.corrective_action,
            actor=args.actor,
        )
    )
    close = subparsers.add_parser("close-finding", help="close a verified audit finding")
    close.add_argument("--finding-id", type=int, required=True)
    close.add_argument("--on", required=True, help="ISO date")
    close.set_defaults(
        handler=lambda store, reg, args: close_finding(
            store, reg, args.finding_id, on_date=args.on, actor=args.actor
        )
    )


def _add_appeal_commands(subparsers: SubParsers) -> None:
    lodge = subparsers.add_parser("lodge-appeal", help="appeal a rejected load")
    lodge.add_argument("--code", required=True)
    lodge.add_argument("--load-id", type=int, required=True)
    lodge.add_argument("--grounds", required=True)
    lodge.add_argument("--lodged-on", required=True, help="ISO date")
    lodge.add_argument("--fee-cents-per-tonne", type=int, default=0)
    lodge.add_argument("--flat-fee-cents", type=int, default=0)
    lodge.set_defaults(
        handler=lambda store, reg, args: lodge_appeal(
            store,
            reg,
            code=args.code,
            load_id=args.load_id,
            grounds=args.grounds,
            lodged_on=args.lodged_on,
            fee_cents_per_tonne=args.fee_cents_per_tonne,
            flat_fee_cents=args.flat_fee_cents,
            actor=args.actor,
        )
    )
    for name, func, help_text in (
        ("review-appeal", review_appeal, "move an appeal under review"),
        ("withdraw-appeal", withdraw_appeal, "withdraw an appeal"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--appeal-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(store, reg, args.appeal_id, actor=args.actor)
        )
    decide = subparsers.add_parser("decide-appeal", help="decide an appeal and reverse its fee")
    decide.add_argument("--appeal-id", type=int, required=True)
    decide.add_argument("--outcome", required=True, help="upheld, overturned or partial")
    decide.add_argument("--decided-on", required=True, help="ISO date")
    decide.add_argument("--reversal-bp", type=int, default=0)
    decide.add_argument("--decision-note", default="")
    decide.set_defaults(
        handler=lambda store, reg, args: decide_appeal(
            store,
            reg,
            args.appeal_id,
            outcome=args.outcome,
            decided_on=args.decided_on,
            reversal_bp=args.reversal_bp,
            decision_note=args.decision_note,
            actor=args.actor,
        )
    )


def _add_report_commands(subparsers: SubParsers) -> None:
    quality = subparsers.add_parser("supplier-quality", help="supplier quality by party")
    quality.add_argument("--facility-id", type=int, default=None)
    quality.add_argument("--period-start", default=None, help="ISO date")
    quality.add_argument("--period-end", default=None, help="ISO date")
    quality.set_defaults(
        handler=lambda store, reg, args: {
            "rows": supplier_quality(
                store,
                facility_id=args.facility_id,
                period_start=args.period_start,
                period_end=args.period_end,
            )
        }
    )
    trend = subparsers.add_parser("contamination-trend", help="monthly contamination by material")
    trend.add_argument("--facility-id", type=int, default=None)
    trend.set_defaults(
        handler=lambda store, reg, args: {"rows": contamination_trend(store, args.facility_id)}
    )
    cards = subparsers.add_parser("published-scorecards", help="published supplier scorecards")
    cards.add_argument("--facility-id", type=int, default=None)
    cards.set_defaults(
        handler=lambda store, reg, args: {"rows": published_scorecards(store, args.facility_id)}
    )
    findings = subparsers.add_parser("findings-summary", help="open and overdue findings")
    findings.add_argument("--on", required=True, help="ISO date")
    findings.set_defaults(handler=lambda store, reg, args: findings_summary(store, args.on))
    appeals = subparsers.add_parser("appeal-outcomes", help="appeal fees and reversals")
    appeals.set_defaults(handler=lambda store, reg, args: appeal_outcomes(store))
    compliance = subparsers.add_parser("sampling-compliance", help="sampling compliance by plan")
    compliance.add_argument("--facility-id", type=int, default=None)
    compliance.set_defaults(
        handler=lambda store, reg, args: {"rows": sampling_compliance(store, args.facility_id)}
    )


def add_inbound_commands(subparsers: SubParsers) -> None:
    """Register inbound quality commands on the parser."""
    _add_scorecard_commands(subparsers)
    _add_audit_commands(subparsers)
    _add_finding_commands(subparsers)
    _add_appeal_commands(subparsers)
    _add_sampling_commands(subparsers)
    _add_report_commands(subparsers)
