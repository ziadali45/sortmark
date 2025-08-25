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

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)
from sortmark.cli_lab_claims import add_claim_ops as _add_claim_ops
from sortmark.lab import (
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
    issue_certificate,
    record_calibration,
    revoke_certificate,
    verify_calibration,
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


def _add_calibration_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "record-calibration",
        "record a calibration check",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--equipment-id", kind=int),
            CommandArg("--instrument-name", required=True),
            CommandArg("--parameter", required=True),
            CommandArg("--unit", default="bp"),
            CommandArg("--reference-value", kind=int, required=True),
            CommandArg("--measured-value", kind=int, required=True),
            CommandArg("--tolerance-value", kind=int, default=0),
            CommandArg("--checked-on", required=True, help_text="ISO date"),
            CommandArg("--next-due-on", default=""),
        ),
        values_handler(
            record_calibration,
            "code",
            "facility_id",
            "equipment_id",
            "instrument_name",
            "parameter",
            "unit",
            "reference_value",
            "measured_value",
            "tolerance_value",
            "checked_on",
            "next_due_on",
        ),
    )
    add_domain_command(
        subparsers,
        "verify-calibration",
        "verify a calibration check",
        (CommandArg("--check-id", kind=int, required=True),),
        id_handler(verify_calibration, "check_id"),
    )


def _lab_report(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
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


def _add_lab_report(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "lab-report",
        "lab turnaround and compliance report",
        (
            CommandArg("--on", required=True, help_text="ISO date for overdue and due checks"),
            CommandArg("--sla-days", kind=int, default=7),
        ),
        _lab_report,
    )


def add_lab_commands(subparsers: SubParsers) -> None:
    """Register lab domain commands on the parser."""
    _add_sample_ops(subparsers)
    _add_test_ops(subparsers)
    _add_certificate_ops(subparsers)
    _add_claim_ops(subparsers)
    _add_calibration_ops(subparsers)
    _add_lab_report(subparsers)
