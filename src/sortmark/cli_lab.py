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
    register_sample,
    report_sample,
    seal_sample,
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
