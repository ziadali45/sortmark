"""Logistics CLI commands: booking, dispatch and export compliance.

Entity groups (``cli_common``) cover record CRUD for carriers,
rates, units, bookings, allocations, movements and documents; the
commands here run the gated domain operations on top, so nothing in
:mod:`sortmark.logistics` is library-only. Every handler returns
JSON-serialisable data and records ``--actor`` in the audit log
through the domain functions.
"""

from __future__ import annotations

from dataclasses import asdict

from sortmark.cli_ops import SubParsers
from sortmark.logistics import (
    allocate_bale,
    book_dispatch,
    quote_haulage,
    start_loading,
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
