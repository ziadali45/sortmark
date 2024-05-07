"""Lab CLI commands: custody, results, certificates, claims.

Entity groups (``cli_common``) cover record CRUD for the eight lab
entities; the commands here run the gated domain operations on
top, so nothing in :mod:`sortmark.lab`, :mod:`sortmark.lab_claims`
or :mod:`sortmark.lab_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the
audit log through the domain functions.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)
from sortmark.lab import (
    claim_valuation,
    dispatch_sample,
    receive_sample,
    record_result,
    register_sample,
    report_sample,
    schedule_test,
    seal_sample,
    start_test,
    verify_result,
)
from sortmark.lab_claims import (
    activate_spec_limit,
    add_claim_evidence,
    decide_claim,
    issue_certificate,
    open_claim,
    record_calibration,
    request_claim_evidence,
    review_claim,
    revoke_certificate,
    settle_claim,
    verify_calibration,
    verify_claim_evidence,
)
from sortmark.lab_reports import (
    calibration_due,
    claim_status_totals,
    claims_by_buyer,
    expiring_certificates,
    lab_compliance,
    overdue_samples,
    pass_rate_by_parameter,
    sample_status_totals,
    turnaround_by_material,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _add_sample_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "register-sample",
        "register a lab sample",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int),
            CommandArg("--shipment-id", kind=int),
            CommandArg("--sample-kind", default="grab"),
            CommandArg("--taken-on", required=True, help_text="ISO date"),
            CommandArg("--taken-by", required=True),
            CommandArg("--weight-grams", kind=int, default=0),
        ),
        values_handler(
            register_sample,
            "code",
            "facility_id",
            "material_id",
            "bale_id",
            "shipment_id",
            "sample_kind",
            "taken_on",
            "taken_by",
            "weight_grams",
        ),
    )
    add_domain_command(
        subparsers,
        "seal-sample",
        "seal a collected sample",
        (
            CommandArg("--sample-id", kind=int, required=True),
            CommandArg("--seal-ref", required=True),
        ),
        id_handler(seal_sample, "sample_id", "seal_ref"),
    )
    add_domain_command(
        subparsers,
        "dispatch-sample",
        "send a sealed sample to the lab",
        (CommandArg("--sample-id", kind=int, required=True),),
        id_handler(dispatch_sample, "sample_id"),
    )
    add_domain_command(
        subparsers,
        "receive-sample",
        "receive a sample into the lab",
        (
            CommandArg("--sample-id", kind=int, required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
        ),
        id_handler(receive_sample, "sample_id", "received_on"),
    )
    add_domain_command(
        subparsers,
        "report-sample",
        "report a finished sample",
        (
            CommandArg("--sample-id", kind=int, required=True),
            CommandArg("--reported-on", required=True, help_text="ISO date"),
        ),
        id_handler(report_sample, "sample_id", "reported_on"),
    )


def _add_test_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "activate-spec-limit",
        "activate a draft spec limit",
        (CommandArg("--limit-id", kind=int, required=True),),
        id_handler(activate_spec_limit, "limit_id"),
    )
    add_domain_command(
        subparsers,
        "schedule-test",
        "queue a lab test on a sample",
        (
            CommandArg("--code", required=True),
            CommandArg("--sample-id", kind=int, required=True),
            CommandArg("--spec-limit-id", kind=int),
            CommandArg("--parameter", required=True),
            CommandArg("--method", default="gravimetric"),
        ),
        values_handler(
            schedule_test, "code", "sample_id", "spec_limit_id", "parameter", "method"
        ),
    )
    add_domain_command(
        subparsers,
        "start-test",
        "start a queued lab test",
        (
            CommandArg("--test-id", kind=int, required=True),
            CommandArg("--analyst", required=True),
            CommandArg("--started-on", required=True, help_text="ISO date"),
        ),
        id_handler(start_test, "test_id", "analyst", "started_on"),
    )
    add_domain_command(
        subparsers,
        "record-result",
        "record a judged test result",
        (
            CommandArg("--test-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--measured-value", kind=int, required=True),
            CommandArg("--recorded-on", required=True, help_text="ISO date"),
        ),
        id_handler(record_result, "test_id", "code", "measured_value", "recorded_on"),
    )
    add_domain_command(
        subparsers,
        "verify-result",
        "verify a recorded test result",
        (CommandArg("--result-id", kind=int, required=True),),
        id_handler(verify_result, "result_id"),
    )


def _add_certificate_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "issue-certificate",
        "issue a certificate on passing verified results",
        (
            CommandArg("--code", required=True),
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
            CommandArg("--expires-on", default=""),
        ),
        call_handler(issue_certificate, "code", "shipment_id", "issued_on", "expires_on"),
    )
    add_domain_command(
        subparsers,
        "revoke-certificate",
        "revoke a quality certificate",
        (CommandArg("--certificate-id", kind=int, required=True),),
        id_handler(revoke_certificate, "certificate_id"),
    )


def _valuation(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return asdict(claim_valuation(args.claimed_kg, args.price_cents_per_tonne, args.excess_bp))


def _add_claim_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "claim-valuation",
        "price a claim shortfall",
        (
            CommandArg("--claimed-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--excess-bp", kind=int, required=True),
        ),
        _valuation,
    )
    add_domain_command(
        subparsers,
        "open-claim",
        "open a priced buyer claim",
        (
            CommandArg("--code", required=True),
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--certificate-id", kind=int),
            CommandArg("--claim-kind", default="contamination"),
            CommandArg("--claimed-on", required=True, help_text="ISO date"),
            CommandArg("--claimed-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--excess-bp", kind=int, required=True),
        ),
        values_handler(
            open_claim,
            "code",
            "shipment_id",
            "party_id",
            "material_id",
            "certificate_id",
            "claim_kind",
            "claimed_on",
            "claimed_kg",
            "price_cents_per_tonne",
            "excess_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "add-claim-evidence",
        "attach evidence to a claim",
        (
            CommandArg("--code", required=True),
            CommandArg("--claim-id", kind=int, required=True),
            CommandArg("--sample-id", kind=int),
            CommandArg("--result-id", kind=int),
            CommandArg("--evidence-kind", default="lab_report"),
            CommandArg("--reference", required=True),
            CommandArg("--received-on", default=""),
        ),
        values_handler(
            add_claim_evidence,
            "code",
            "claim_id",
            "sample_id",
            "result_id",
            "evidence_kind",
            "reference",
            "received_on",
        ),
    )
    add_domain_command(
        subparsers,
        "verify-claim-evidence",
        "verify claim evidence",
        (CommandArg("--evidence-id", kind=int, required=True),),
        id_handler(verify_claim_evidence, "evidence_id"),
    )
    add_domain_command(
        subparsers,
        "review-claim",
        "move a claim under review",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(review_claim, "claim_id"),
    )
    add_domain_command(
        subparsers,
        "request-claim-evidence",
        "ask buyer for evidence",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(request_claim_evidence, "claim_id"),
    )
    add_domain_command(
        subparsers,
        "decide-claim",
        "decide a claim under review",
        (
            CommandArg("--claim-id", kind=int, required=True),
            CommandArg("--decision", required=True),
            CommandArg("--decided-on", required=True, help_text="ISO date"),
            CommandArg("--approved-cents", kind=int),
        ),
        id_handler(decide_claim, "claim_id", "decision", "decided_on", "approved_cents"),
    )
    add_domain_command(
        subparsers,
        "settle-claim",
        "settle an accepted claim",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(settle_claim, "claim_id"),
    )


def _add_calibration_ops(subparsers: SubParsers) -> None:
    record = subparsers.add_parser("record-calibration", help="record a calibration check")
    record.add_argument("--code", required=True)
    record.add_argument("--facility-id", type=int, required=True)
    record.add_argument("--equipment-id", type=int, default=None)
    record.add_argument("--instrument-name", required=True)
    record.add_argument("--parameter", required=True)
    record.add_argument("--unit", default="bp")
    record.add_argument("--reference-value", type=int, required=True)
    record.add_argument("--measured-value", type=int, required=True)
    record.add_argument("--tolerance-value", type=int, default=0)
    record.add_argument("--checked-on", required=True, help="ISO date")
    record.add_argument("--next-due-on", default="")
    record.set_defaults(
        handler=lambda store, reg, args: record_calibration(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "equipment_id": args.equipment_id,
                "instrument_name": args.instrument_name,
                "parameter": args.parameter,
                "unit": args.unit,
                "reference_value": args.reference_value,
                "measured_value": args.measured_value,
                "tolerance_value": args.tolerance_value,
                "checked_on": args.checked_on,
                "next_due_on": args.next_due_on,
            },
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-calibration", help="verify a calibration check")
    verify.add_argument("--check-id", type=int, required=True)
    verify.set_defaults(
        handler=lambda store, reg, args: verify_calibration(
            store, reg, args.check_id, actor=args.actor
        )
    )


def _add_lab_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("lab-report", help="lab turnaround and compliance report")
    cmd.add_argument("--on", required=True, help="ISO date for overdue and due checks")
    cmd.add_argument("--sla-days", type=int, default=7)
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "compliance": lab_compliance(store, on_date=args.on, sla_days=args.sla_days),
            "sample_status": sample_status_totals(store),
            "turnaround_by_material": turnaround_by_material(store),
            "overdue_samples": overdue_samples(store, on_date=args.on, sla_days=args.sla_days),
            "pass_rate_by_parameter": pass_rate_by_parameter(store),
            "expiring_certificates": expiring_certificates(store, on_date=args.on),
            "claim_status": claim_status_totals(store),
            "claims_by_buyer": claims_by_buyer(store),
            "calibration_due": calibration_due(store, on_date=args.on),
        }
    )


def add_lab_commands(subparsers: SubParsers) -> None:
    """Register lab domain commands on the parser."""
    _add_sample_ops(subparsers)
    _add_test_ops(subparsers)
    _add_certificate_ops(subparsers)
    _add_claim_ops(subparsers)
    _add_calibration_ops(subparsers)
    _add_lab_report(subparsers)
