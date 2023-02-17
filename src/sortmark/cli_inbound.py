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

from sortmark.inbound_quality import (
    acknowledge_finding,
    build_scorecard,
    cancel_audit,
    close_finding,
    complete_audit,
    correct_finding,
    escalate_finding,
    publish_scorecard,
    raise_finding,
    start_audit,
    verify_finding,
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


def add_inbound_commands(subparsers: SubParsers) -> None:
    """Register inbound quality commands on the parser."""
    _add_scorecard_commands(subparsers)
    _add_audit_commands(subparsers)
    _add_finding_commands(subparsers)
