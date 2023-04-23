"""Inbound quality CLI commands.

Entity groups cover record CRUD for the six inbound entities; these
commands run the scorecard, audit, finding, appeal and sampling
rules and reports, so no inbound logic is library-only. Handlers
return JSON-serialisable data and record ``--actor`` through the
domain functions.
"""

from __future__ import annotations

import argparse
from typing import TypeAlias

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

SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def _add_scorecard_commands(subparsers: SubParsers) -> None:
    build = subparsers.add_parser("build-scorecard", help="build a supplier scorecard")
    build.add_argument("--code", required=True)
    build.add_argument("--party-id", type=int, required=True)
    build.add_argument("--facility-id", type=int, required=True)
    build.add_argument("--material-id", type=int, default=None)
    build.add_argument("--period-start", required=True, help="ISO date")
    build.add_argument("--period-end", required=True, help="ISO date")
    build.set_defaults(
        handler=lambda store, reg, args: build_scorecard(
            store,
            reg,
            code=args.code,
            party_id=args.party_id,
            facility_id=args.facility_id,
            material_id=args.material_id,
            period_start=args.period_start,
            period_end=args.period_end,
            actor=args.actor,
        )
    )
    publish = subparsers.add_parser("publish-scorecard", help="publish a draft scorecard")
    publish.add_argument("--scorecard-id", type=int, required=True)
    publish.set_defaults(
        handler=lambda store, reg, args: publish_scorecard(
            store, reg, args.scorecard_id, actor=args.actor
        )
    )


def _add_audit_commands(subparsers: SubParsers) -> None:
    for name, func, help_text in (
        ("start-audit", start_audit, "start a scheduled contamination audit"),
        ("complete-audit", complete_audit, "complete an audit with no open critical findings"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--audit-id", type=int, required=True)
        cmd.add_argument("--on", required=True, help="ISO date")
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(
                store, reg, args.audit_id, on_date=args.on, actor=args.actor
            )
        )
    cancel = subparsers.add_parser("cancel-audit", help="cancel a contamination audit")
    cancel.add_argument("--audit-id", type=int, required=True)
    cancel.set_defaults(
        handler=lambda store, reg, args: cancel_audit(store, reg, args.audit_id, actor=args.actor)
    )
    raise_cmd = subparsers.add_parser("raise-finding", help="raise an audit finding")
    raise_cmd.add_argument("--code", required=True)
    raise_cmd.add_argument("--audit-id", type=int, required=True)
    raise_cmd.add_argument("--load-id", type=int, default=None)
    raise_cmd.add_argument("--sample-id", type=int, default=None)
    raise_cmd.add_argument("--category", required=True)
    raise_cmd.add_argument("--severity", default="minor")
    raise_cmd.add_argument("--title", required=True)
    raise_cmd.add_argument("--due-on", required=True, help="ISO date")
    raise_cmd.set_defaults(
        handler=lambda store, reg, args: raise_finding(
            store,
            reg,
            {
                "code": args.code,
                "audit_id": args.audit_id,
                "load_id": args.load_id,
                "sample_id": args.sample_id,
                "category": args.category,
                "severity": args.severity,
                "title": args.title,
                "due_on": args.due_on,
            },
            actor=args.actor,
        )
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
