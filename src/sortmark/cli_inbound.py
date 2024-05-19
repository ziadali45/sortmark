"""Inbound quality CLI commands.

Entity groups cover record CRUD for the six inbound entities; these
commands run the scorecard, audit, finding, appeal and sampling
rules and reports, so no inbound logic is library-only. Handlers
return JSON-serialisable data and record ``--actor`` through the
domain functions.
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
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
    add_domain_command(
        subparsers,
        "acknowledge-finding",
        "acknowledge an audit finding",
        (CommandArg("--finding-id", kind=int, required=True),),
        id_handler(acknowledge_finding, "finding_id"),
    )
    add_domain_command(
        subparsers,
        "escalate-finding",
        "escalate an audit finding",
        (CommandArg("--finding-id", kind=int, required=True),),
        id_handler(escalate_finding, "finding_id"),
    )
    add_domain_command(
        subparsers,
        "verify-finding",
        "verify a corrected audit finding",
        (CommandArg("--finding-id", kind=int, required=True),),
        id_handler(verify_finding, "finding_id"),
    )
    add_domain_command(
        subparsers,
        "correct-finding",
        "record corrective action",
        (
            CommandArg("--finding-id", kind=int, required=True),
            CommandArg("--corrective-action", required=True),
        ),
        id_handler(correct_finding, "finding_id", "corrective_action"),
    )
    add_domain_command(
        subparsers,
        "close-finding",
        "close a verified audit finding",
        (
            CommandArg("--finding-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(close_finding, "finding_id", "on_date"),
    )


def _add_appeal_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "lodge-appeal",
        "appeal a rejected load",
        (
            CommandArg("--code", required=True),
            CommandArg("--load-id", kind=int, required=True),
            CommandArg("--grounds", required=True),
            CommandArg("--lodged-on", required=True, help_text="ISO date"),
            CommandArg("--fee-cents-per-tonne", kind=int, default=0),
            CommandArg("--flat-fee-cents", kind=int, default=0),
        ),
        call_handler(
            lodge_appeal,
            "code",
            "load_id",
            "grounds",
            "lodged_on",
            "fee_cents_per_tonne",
            "flat_fee_cents",
        ),
    )
    add_domain_command(
        subparsers,
        "review-appeal",
        "move an appeal under review",
        (CommandArg("--appeal-id", kind=int, required=True),),
        id_handler(review_appeal, "appeal_id"),
    )
    add_domain_command(
        subparsers,
        "withdraw-appeal",
        "withdraw an appeal",
        (CommandArg("--appeal-id", kind=int, required=True),),
        id_handler(withdraw_appeal, "appeal_id"),
    )
    add_domain_command(
        subparsers,
        "decide-appeal",
        "decide an appeal and reverse its fee",
        (
            CommandArg("--appeal-id", kind=int, required=True),
            CommandArg("--outcome", required=True, help_text="upheld, overturned or partial"),
            CommandArg("--decided-on", required=True, help_text="ISO date"),
            CommandArg("--reversal-bp", kind=int, default=0),
            CommandArg("--decision-note", default=""),
        ),
        id_handler(
            decide_appeal, "appeal_id", "outcome", "decided_on", "reversal_bp", "decision_note"
        ),
    )


def _supplier_quality(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "rows": supplier_quality(
            store,
            facility_id=args.facility_id,
            period_start=args.period_start,
            period_end=args.period_end,
        )
    }


def _contamination_trend(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": contamination_trend(store, args.facility_id)}


def _published_scorecards(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": published_scorecards(store, args.facility_id)}


def _findings_summary(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return findings_summary(store, args.on_date)


def _appeal_outcomes(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return appeal_outcomes(store)


def _sampling_compliance(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": sampling_compliance(store, args.facility_id)}


def _add_report_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "supplier-quality",
        "supplier quality by party",
        (
            CommandArg("--facility-id", kind=int),
            CommandArg("--period-start", help_text="ISO date"),
            CommandArg("--period-end", help_text="ISO date"),
        ),
        _supplier_quality,
    )
    add_domain_command(
        subparsers,
        "contamination-trend",
        "monthly contamination by material",
        (CommandArg("--facility-id", kind=int),),
        _contamination_trend,
    )
    add_domain_command(
        subparsers,
        "published-scorecards",
        "published supplier scorecards",
        (CommandArg("--facility-id", kind=int),),
        _published_scorecards,
    )
    add_domain_command(
        subparsers,
        "findings-summary",
        "open and overdue findings",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _findings_summary,
    )
    add_domain_command(
        subparsers,
        "appeal-outcomes",
        "appeal fees and reversals",
        (),
        _appeal_outcomes,
    )
    add_domain_command(
        subparsers,
        "sampling-compliance",
        "sampling compliance by plan",
        (CommandArg("--facility-id", kind=int),),
        _sampling_compliance,
    )


def add_inbound_commands(subparsers: SubParsers) -> None:
    """Register inbound quality commands on the parser."""
    _add_scorecard_commands(subparsers)
    _add_audit_commands(subparsers)
    _add_finding_commands(subparsers)
    _add_appeal_commands(subparsers)
    _add_sampling_commands(subparsers)
    _add_report_commands(subparsers)
