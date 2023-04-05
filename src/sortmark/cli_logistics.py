"""Logistics CLI commands: booking, dispatch and export compliance.

Entity groups (``cli_common``) cover record CRUD for carriers,
rates, units, bookings, allocations, movements and documents; the
commands here run the gated domain operations on top, so nothing in
:mod:`sortmark.logistics`, :mod:`sortmark.dispatch` or
:mod:`sortmark.export_docs` is library-only. Every handler returns
JSON-serialisable data and records ``--actor`` in the audit log
through the domain functions.
"""

from __future__ import annotations

from dataclasses import asdict

from sortmark.cli_common import SubParsers
from sortmark.dispatch import (
    allocate_bale,
    cancel_booking,
    deliver_booking,
    dispatch_booking,
    start_loading,
)
from sortmark.export_docs import create_export_checklist, prepare_document, verify_document
from sortmark.logistics import book_dispatch, quote_haulage
from sortmark.logistics_reports import (
    booking_status_totals,
    carrier_utilisation,
    export_completeness,
    haulage_cost_by_carrier,
    overdue_bookings,
)


def _add_quote_haulage(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("quote-haulage", help="quote haulage per tonne-kilometre")
    cmd.add_argument("--kg", type=int, required=True)
    cmd.add_argument("--distance-km", type=int, required=True)
    cmd.add_argument("--rate-cents-per-tonne-km", type=int, required=True)
    cmd.add_argument("--min-charge-cents", type=int, default=0)
    cmd.add_argument("--fuel-surcharge-bp", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: asdict(
            quote_haulage(
                args.kg,
                args.distance_km,
                rate_cents_per_tonne_km=args.rate_cents_per_tonne_km,
                min_charge_cents=args.min_charge_cents,
                fuel_surcharge_bp=args.fuel_surcharge_bp,
            )
        )
    )


def _add_book_dispatch(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("book-dispatch", help="book a confirmed shipment with a carrier")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--shipment-id", type=int, required=True)
    cmd.add_argument("--carrier-id", type=int, required=True)
    cmd.add_argument("--rate-id", type=int, default=None)
    cmd.add_argument("--unit-id", type=int, default=None)
    cmd.add_argument("--facility-id", type=int, required=True)
    cmd.add_argument("--destination", required=True)
    cmd.add_argument("--destination-country", default="")
    cmd.add_argument("--export-flag", default="domestic")
    cmd.add_argument("--planned-on", required=True, help="ISO date")
    cmd.add_argument("--capacity-kg", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: book_dispatch(
            store,
            reg,
            {
                "code": args.code,
                "shipment_id": args.shipment_id,
                "carrier_id": args.carrier_id,
                "rate_id": args.rate_id,
                "unit_id": args.unit_id,
                "facility_id": args.facility_id,
                "destination": args.destination,
                "destination_country": args.destination_country,
                "export_flag": args.export_flag,
                "planned_on": args.planned_on,
                "capacity_kg": args.capacity_kg,
            },
            actor=args.actor,
        )
    )


def _add_allocate_bale(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("allocate-bale", help="allocate a stored bale to a booking")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--booking-id", type=int, required=True)
    cmd.add_argument("--bale-id", type=int, required=True)
    cmd.set_defaults(
        handler=lambda store, reg, args: allocate_bale(
            store, reg, args.booking_id, args.bale_id, code=args.code, actor=args.actor
        )
    )


def _add_start_loading(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("start-loading", help="move a booked load to loading")
    cmd.add_argument("--booking-id", type=int, required=True)
    cmd.set_defaults(
        handler=lambda store, reg, args: start_loading(
            store, reg, args.booking_id, actor=args.actor
        )
    )


def _add_dispatch_ops(subparsers: SubParsers) -> None:
    dispatch = subparsers.add_parser("dispatch-load", help="dispatch a loading booking")
    dispatch.add_argument("--booking-id", type=int, required=True)
    dispatch.add_argument("--dispatched-on", required=True, help="ISO date")
    dispatch.add_argument("--movement-code", default=None)
    dispatch.set_defaults(
        handler=lambda store, reg, args: dispatch_booking(
            store,
            reg,
            args.booking_id,
            dispatched_on=args.dispatched_on,
            movement_code=args.movement_code,
            actor=args.actor,
        )
    )
    deliver = subparsers.add_parser("deliver-load", help="deliver a dispatched booking")
    deliver.add_argument("--booking-id", type=int, required=True)
    deliver.add_argument("--delivered-on", required=True, help="ISO date")
    deliver.set_defaults(
        handler=lambda store, reg, args: deliver_booking(
            store, reg, args.booking_id, delivered_on=args.delivered_on, actor=args.actor
        )
    )
    cancel = subparsers.add_parser("cancel-load", help="cancel a booking before dispatch")
    cancel.add_argument("--booking-id", type=int, required=True)
    cancel.set_defaults(
        handler=lambda store, reg, args: cancel_booking(
            store, reg, args.booking_id, actor=args.actor
        )
    )


def _add_export_ops(subparsers: SubParsers) -> None:
    checklist = subparsers.add_parser("export-checklist", help="create a shipment checklist")
    checklist.add_argument("--code-prefix", required=True)
    checklist.add_argument("--shipment-id", type=int, required=True)
    checklist.add_argument("--booking-id", type=int, default=None)
    checklist.add_argument("--export-flag", default="export")
    checklist.add_argument("--include-optional", action="store_true")
    checklist.set_defaults(
        handler=lambda store, reg, args: {
            "documents": create_export_checklist(
                store,
                reg,
                args.shipment_id,
                code_prefix=args.code_prefix,
                export_flag=args.export_flag,
                booking_id=args.booking_id,
                include_optional=args.include_optional,
                actor=args.actor,
            )
        }
    )
    prepare = subparsers.add_parser("prepare-export-doc", help="prepare an export document")
    prepare.add_argument("--document-id", type=int, required=True)
    prepare.add_argument("--reference", required=True)
    prepare.add_argument("--issued-on", required=True, help="ISO date")
    prepare.add_argument("--expires-on", default="")
    prepare.set_defaults(
        handler=lambda store, reg, args: prepare_document(
            store,
            reg,
            args.document_id,
            reference=args.reference,
            issued_on=args.issued_on,
            expires_on=args.expires_on,
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-export-doc", help="verify a prepared export document")
    verify.add_argument("--document-id", type=int, required=True)
    verify.add_argument("--verified-by", required=True)
    verify.add_argument("--on", required=True, help="ISO date")
    verify.set_defaults(
        handler=lambda store, reg, args: verify_document(
            store,
            reg,
            args.document_id,
            verified_by=args.verified_by,
            on_date=args.on,
            actor=args.actor,
        )
    )


def _add_logistics_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("logistics-report", help="haulage cost and compliance report")
    cmd.add_argument("--on", required=True, help="ISO date for overdue bookings")
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "cost_by_carrier": haulage_cost_by_carrier(store),
            "carrier_utilisation": carrier_utilisation(store),
            "booking_status": booking_status_totals(store),
            "export_completeness": export_completeness(store),
            "overdue_bookings": overdue_bookings(store, on_date=args.on),
        }
    )


def add_logistics_commands(subparsers: SubParsers) -> None:
    """Register logistics domain commands on the parser."""
    _add_quote_haulage(subparsers)
    _add_book_dispatch(subparsers)
    _add_allocate_bale(subparsers)
    _add_start_loading(subparsers)
    _add_dispatch_ops(subparsers)
    _add_export_ops(subparsers)
    _add_logistics_report(subparsers)
