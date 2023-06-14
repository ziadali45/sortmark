"""Lab CLI commands: custody, results, certificates, claims.

Entity groups (``cli_common``) cover record CRUD for the eight lab
entities; the commands here run the gated domain operations on
top, so nothing in :mod:`sortmark.lab`, :mod:`sortmark.lab_claims`
or :mod:`sortmark.lab_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the
audit log through the domain functions.
"""

from __future__ import annotations

from dataclasses import asdict

from sortmark.cli_common import SubParsers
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


def _add_sample_ops(subparsers: SubParsers) -> None:
    register = subparsers.add_parser("register-sample", help="register a lab sample")
    register.add_argument("--code", required=True)
    register.add_argument("--facility-id", type=int, required=True)
    register.add_argument("--material-id", type=int, required=True)
    register.add_argument("--bale-id", type=int, default=None)
    register.add_argument("--shipment-id", type=int, default=None)
    register.add_argument("--sample-kind", default="grab")
    register.add_argument("--taken-on", required=True, help="ISO date")
    register.add_argument("--taken-by", required=True)
    register.add_argument("--weight-grams", type=int, default=0)
    register.set_defaults(
        handler=lambda store, reg, args: register_sample(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "material_id": args.material_id,
                "bale_id": args.bale_id,
                "shipment_id": args.shipment_id,
                "sample_kind": args.sample_kind,
                "taken_on": args.taken_on,
                "taken_by": args.taken_by,
                "weight_grams": args.weight_grams,
            },
            actor=args.actor,
        )
    )
    seal = subparsers.add_parser("seal-sample", help="seal a collected sample")
    seal.add_argument("--sample-id", type=int, required=True)
    seal.add_argument("--seal-ref", required=True)
    seal.set_defaults(
        handler=lambda store, reg, args: seal_sample(
            store, reg, args.sample_id, seal_ref=args.seal_ref, actor=args.actor
        )
    )
    dispatch = subparsers.add_parser("dispatch-sample", help="send a sealed sample to the lab")
    dispatch.add_argument("--sample-id", type=int, required=True)
    dispatch.set_defaults(
        handler=lambda store, reg, args: dispatch_sample(
            store, reg, args.sample_id, actor=args.actor
        )
    )
    receive = subparsers.add_parser("receive-sample", help="receive a sample into the lab")
    receive.add_argument("--sample-id", type=int, required=True)
    receive.add_argument("--received-on", required=True, help="ISO date")
    receive.set_defaults(
        handler=lambda store, reg, args: receive_sample(
            store, reg, args.sample_id, received_on=args.received_on, actor=args.actor
        )
    )
    report = subparsers.add_parser("report-sample", help="report a finished sample")
    report.add_argument("--sample-id", type=int, required=True)
    report.add_argument("--reported-on", required=True, help="ISO date")
    report.set_defaults(
        handler=lambda store, reg, args: report_sample(
            store, reg, args.sample_id, reported_on=args.reported_on, actor=args.actor
        )
    )


def _add_test_ops(subparsers: SubParsers) -> None:
    activate = subparsers.add_parser("activate-spec-limit", help="activate a draft spec limit")
    activate.add_argument("--limit-id", type=int, required=True)
    activate.set_defaults(
        handler=lambda store, reg, args: activate_spec_limit(
            store, reg, args.limit_id, actor=args.actor
        )
    )
    schedule = subparsers.add_parser("schedule-test", help="queue a lab test on a sample")
    schedule.add_argument("--code", required=True)
    schedule.add_argument("--sample-id", type=int, required=True)
    schedule.add_argument("--spec-limit-id", type=int, default=None)
    schedule.add_argument("--parameter", required=True)
    schedule.add_argument("--method", default="gravimetric")
    schedule.set_defaults(
        handler=lambda store, reg, args: schedule_test(
            store,
            reg,
            {
                "code": args.code,
                "sample_id": args.sample_id,
                "spec_limit_id": args.spec_limit_id,
                "parameter": args.parameter,
                "method": args.method,
            },
            actor=args.actor,
        )
    )
    start = subparsers.add_parser("start-test", help="start a queued lab test")
    start.add_argument("--test-id", type=int, required=True)
    start.add_argument("--analyst", required=True)
    start.add_argument("--started-on", required=True, help="ISO date")
    start.set_defaults(
        handler=lambda store, reg, args: start_test(
            store,
            reg,
            args.test_id,
            analyst=args.analyst,
            started_on=args.started_on,
            actor=args.actor,
        )
    )
    record = subparsers.add_parser("record-result", help="record a judged test result")
    record.add_argument("--test-id", type=int, required=True)
    record.add_argument("--code", required=True)
    record.add_argument("--measured-value", type=int, required=True)
    record.add_argument("--recorded-on", required=True, help="ISO date")
    record.set_defaults(
        handler=lambda store, reg, args: record_result(
            store,
            reg,
            args.test_id,
            code=args.code,
            measured_value=args.measured_value,
            recorded_on=args.recorded_on,
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-result", help="verify a recorded test result")
    verify.add_argument("--result-id", type=int, required=True)
    verify.set_defaults(
        handler=lambda store, reg, args: verify_result(store, reg, args.result_id, actor=args.actor)
    )


def _add_certificate_ops(subparsers: SubParsers) -> None:
    issue = subparsers.add_parser(
        "issue-certificate", help="issue a certificate on passing verified results"
    )
    issue.add_argument("--code", required=True)
    issue.add_argument("--shipment-id", type=int, required=True)
    issue.add_argument("--issued-on", required=True, help="ISO date")
    issue.add_argument("--expires-on", default="")
    issue.set_defaults(
        handler=lambda store, reg, args: issue_certificate(
            store,
            reg,
            code=args.code,
            shipment_id=args.shipment_id,
            issued_on=args.issued_on,
            expires_on=args.expires_on,
            actor=args.actor,
        )
    )
    revoke = subparsers.add_parser("revoke-certificate", help="revoke a quality certificate")
    revoke.add_argument("--certificate-id", type=int, required=True)
    revoke.set_defaults(
        handler=lambda store, reg, args: revoke_certificate(
            store, reg, args.certificate_id, actor=args.actor
        )
    )


def _add_claim_ops(subparsers: SubParsers) -> None:
    valuation = subparsers.add_parser("claim-valuation", help="price a claim shortfall")
    valuation.add_argument("--claimed-kg", type=int, required=True)
    valuation.add_argument("--price-cents-per-tonne", type=int, required=True)
    valuation.add_argument("--excess-bp", type=int, required=True)
    valuation.set_defaults(
        handler=lambda store, reg, args: asdict(
            claim_valuation(args.claimed_kg, args.price_cents_per_tonne, args.excess_bp)
        )
    )
    open_cmd = subparsers.add_parser("open-claim", help="open a priced buyer claim")
    open_cmd.add_argument("--code", required=True)
    open_cmd.add_argument("--shipment-id", type=int, required=True)
    open_cmd.add_argument("--party-id", type=int, required=True)
    open_cmd.add_argument("--material-id", type=int, required=True)
    open_cmd.add_argument("--certificate-id", type=int, default=None)
    open_cmd.add_argument("--claim-kind", default="contamination")
    open_cmd.add_argument("--claimed-on", required=True, help="ISO date")
    open_cmd.add_argument("--claimed-kg", type=int, required=True)
    open_cmd.add_argument("--price-cents-per-tonne", type=int, required=True)
    open_cmd.add_argument("--excess-bp", type=int, required=True)
    open_cmd.set_defaults(
        handler=lambda store, reg, args: open_claim(
            store,
            reg,
            {
                "code": args.code,
                "shipment_id": args.shipment_id,
                "party_id": args.party_id,
                "material_id": args.material_id,
                "certificate_id": args.certificate_id,
                "claim_kind": args.claim_kind,
                "claimed_on": args.claimed_on,
                "claimed_kg": args.claimed_kg,
                "price_cents_per_tonne": args.price_cents_per_tonne,
                "excess_bp": args.excess_bp,
            },
            actor=args.actor,
        )
    )
    evidence = subparsers.add_parser("add-claim-evidence", help="attach evidence to a claim")
    evidence.add_argument("--code", required=True)
    evidence.add_argument("--claim-id", type=int, required=True)
    evidence.add_argument("--sample-id", type=int, default=None)
    evidence.add_argument("--result-id", type=int, default=None)
    evidence.add_argument("--evidence-kind", default="lab_report")
    evidence.add_argument("--reference", required=True)
    evidence.add_argument("--received-on", default="")
    evidence.set_defaults(
        handler=lambda store, reg, args: add_claim_evidence(
            store,
            reg,
            {
                "code": args.code,
                "claim_id": args.claim_id,
                "sample_id": args.sample_id,
                "result_id": args.result_id,
                "evidence_kind": args.evidence_kind,
                "reference": args.reference,
                "received_on": args.received_on,
            },
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-claim-evidence", help="verify claim evidence")
    verify.add_argument("--evidence-id", type=int, required=True)
    verify.set_defaults(
        handler=lambda store, reg, args: verify_claim_evidence(
            store, reg, args.evidence_id, actor=args.actor
        )
    )
    review = subparsers.add_parser("review-claim", help="move a claim under review")
    review.add_argument("--claim-id", type=int, required=True)
    review.set_defaults(
        handler=lambda store, reg, args: review_claim(store, reg, args.claim_id, actor=args.actor)
    )
    request = subparsers.add_parser("request-claim-evidence", help="ask buyer for evidence")
    request.add_argument("--claim-id", type=int, required=True)
    request.set_defaults(
        handler=lambda store, reg, args: request_claim_evidence(
            store, reg, args.claim_id, actor=args.actor
        )
    )
    decide = subparsers.add_parser("decide-claim", help="decide a claim under review")
    decide.add_argument("--claim-id", type=int, required=True)
    decide.add_argument("--decision", required=True)
    decide.add_argument("--decided-on", required=True, help="ISO date")
    decide.add_argument("--approved-cents", type=int, default=None)
    decide.set_defaults(
        handler=lambda store, reg, args: decide_claim(
            store,
            reg,
            args.claim_id,
            decision=args.decision,
            decided_on=args.decided_on,
            approved_cents=args.approved_cents,
            actor=args.actor,
        )
    )
    settle = subparsers.add_parser("settle-claim", help="settle an accepted claim")
    settle.add_argument("--claim-id", type=int, required=True)
    settle.set_defaults(
        handler=lambda store, reg, args: settle_claim(store, reg, args.claim_id, actor=args.actor)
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
