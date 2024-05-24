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

import argparse
from dataclasses import asdict

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
    values_handler,
)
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
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _quote_haulage(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    quote = quote_haulage(
        args.kg,
        args.distance_km,
        rate_cents_per_tonne_km=args.rate_cents_per_tonne_km,
        min_charge_cents=args.min_charge_cents,
        fuel_surcharge_bp=args.fuel_surcharge_bp,
    )
    return asdict(quote)


def _add_quote_haulage(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "quote-haulage",
        "quote haulage per tonne-kilometre",
        (
            CommandArg("--kg", kind=int, required=True),
            CommandArg("--distance-km", kind=int, required=True),
            CommandArg("--rate-cents-per-tonne-km", kind=int, required=True),
            CommandArg("--min-charge-cents", kind=int, default=0),
            CommandArg("--fuel-surcharge-bp", kind=int, default=0),
        ),
        _quote_haulage,
    )


def _add_book_dispatch(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "book-dispatch",
        "book a confirmed shipment with a carrier",
        (
            CommandArg("--code", required=True),
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--carrier-id", kind=int, required=True),
            CommandArg("--rate-id", kind=int),
            CommandArg("--unit-id", kind=int),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--destination", required=True),
            CommandArg("--destination-country", default=""),
            CommandArg("--export-flag", default="domestic"),
            CommandArg("--planned-on", required=True, help_text="ISO date"),
            CommandArg("--capacity-kg", kind=int, default=0),
        ),
        values_handler(
            book_dispatch,
            "code",
            "shipment_id",
            "carrier_id",
            "rate_id",
            "unit_id",
            "facility_id",
            "destination",
            "destination_country",
            "export_flag",
            "planned_on",
            "capacity_kg",
        ),
    )


def _allocate_bale(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return allocate_bale(
        store, registry, args.booking_id, args.bale_id, code=args.code, actor=args.actor
    )


def _add_allocate_bale(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "allocate-bale",
        "allocate a stored bale to a booking",
        (
            CommandArg("--code", required=True),
            CommandArg("--booking-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int, required=True),
        ),
        _allocate_bale,
    )


def _add_start_loading(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "start-loading",
        "move a booked load to loading",
        (CommandArg("--booking-id", kind=int, required=True),),
        id_handler(start_loading, "booking_id"),
    )


def _add_dispatch_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "dispatch-load",
        "dispatch a loading booking",
        (
            CommandArg("--booking-id", kind=int, required=True),
            CommandArg("--dispatched-on", required=True, help_text="ISO date"),
            CommandArg("--movement-code"),
        ),
        id_handler(dispatch_booking, "booking_id", "dispatched_on", "movement_code"),
    )
    add_domain_command(
        subparsers,
        "deliver-load",
        "deliver a dispatched booking",
        (
            CommandArg("--booking-id", kind=int, required=True),
            CommandArg("--delivered-on", required=True, help_text="ISO date"),
        ),
        id_handler(deliver_booking, "booking_id", "delivered_on"),
    )
    add_domain_command(
        subparsers,
        "cancel-load",
        "cancel a booking before dispatch",
        (CommandArg("--booking-id", kind=int, required=True),),
        id_handler(cancel_booking, "booking_id"),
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
