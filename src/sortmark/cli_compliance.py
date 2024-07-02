"""Compliance CLI commands.

Entity groups cover record CRUD for accreditations, evidence
notes, producer returns, return lines, submissions, permit
returns, obligations and regulator visits; the commands here
run the gated domain operations. Write commands need
``compliance.write``; the combined report needs
``report.view``.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.compliance import (
    complete_regulator_visit,
    fulfil_obligation,
    issue_evidence_note,
    redeem_evidence,
    submit_producer_return,
    submit_regulatory_submission,
)
from sortmark.compliance_reports import compliance_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

COMPLIANCE_COMMAND_PERMISSIONS = {
    "issue-evidence-note": "compliance.write",
    "redeem-evidence": "compliance.write",
    "submit-producer-return": "compliance.write",
    "submit-regulatory-submission": "compliance.write",
    "complete-regulator-visit": "compliance.write",
    "fulfil-obligation": "compliance.write",
    "compliance-report": "report.view",
}


def _report(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return compliance_report(store, registry, args.on)


def add_compliance_commands(subparsers: SubParsers) -> None:
    """Register compliance domain commands on the parser."""
    add_domain_command(
        subparsers,
        "issue-evidence-note",
        "issue evidence against an accreditation",
        (
            CommandArg("--accreditation-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
            CommandArg("--quantity-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
        ),
        id_handler(
            issue_evidence_note,
            "accreditation_id",
            "code",
            "material_id",
            "party_id",
            "issued_on",
            "quantity_kg",
            "price_cents_per_tonne",
        ),
    )
    add_domain_command(
        subparsers,
        "redeem-evidence",
        "redeem evidence against a return line",
        (
            CommandArg("--note-id", kind=int, required=True),
            CommandArg("--return-line-id", kind=int, required=True),
            CommandArg("--quantity-kg", kind=int, required=True),
        ),
        id_handler(redeem_evidence, "note_id", "return_line_id", "quantity_kg"),
    )
    add_domain_command(
        subparsers,
        "submit-producer-return",
        "submit a draft producer return",
        (CommandArg("--return-id", kind=int, required=True),),
        id_handler(submit_producer_return, "return_id"),
    )
    add_domain_command(
        subparsers,
        "submit-regulatory-submission",
        "submit a regulatory submission",
        (
            CommandArg("--submission-id", kind=int, required=True),
            CommandArg("--submitted-on", required=True, help_text="ISO date"),
        ),
        id_handler(submit_regulatory_submission, "submission_id", "submitted_on"),
    )
    add_domain_command(
        subparsers,
        "complete-regulator-visit",
        "complete a regulator visit",
        (
            CommandArg("--visit-id", kind=int, required=True),
            CommandArg("--findings", kind=int, required=True),
            CommandArg("--major-findings", kind=int, required=True),
        ),
        id_handler(complete_regulator_visit, "visit_id", "findings", "major_findings"),
    )
    add_domain_command(
        subparsers,
        "fulfil-obligation",
        "fulfil part of an obligation",
        (
            CommandArg("--obligation-id", kind=int, required=True),
            CommandArg("--quantity-kg", kind=int, required=True),
        ),
        id_handler(fulfil_obligation, "obligation_id", "quantity_kg"),
    )
    add_domain_command(
        subparsers,
        "compliance-report",
        "combined compliance report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _report,
    )
