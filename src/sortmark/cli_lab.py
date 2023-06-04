"""Lab CLI commands: custody, results, certificates, claims.

Entity groups (``cli_common``) cover record CRUD for the eight lab
entities; the commands here run the gated domain operations on
top, so nothing in :mod:`sortmark.lab`, :mod:`sortmark.lab_claims`
or :mod:`sortmark.lab_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the
audit log through the domain functions.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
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
from sortmark.lab_claims import activate_spec_limit, issue_certificate, revoke_certificate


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
