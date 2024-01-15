"""Procurement CLI commands: requisitions, orders, receipts, matching.

Entity groups cover record CRUD for the eight procurement
entities; the commands here run the gated operations on top, so
nothing in :mod:`sortmark.procurement` is library-only. Write
commands need the ``procurement.write`` permission; the combined
report is a read. Receipt deliveries are given as comma-separated
``line-id:received:rejected`` triples.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import SubParsers
from sortmark.errors import ValidationError
from sortmark.procurement import (
    OrderTotals,
    approve_requisition,
    convert_requisition,
    submit_requisition,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store

PROCUREMENT_COMMAND_PERMISSIONS = {
    "submit-requisition": "procurement.write",
    "approve-requisition": "procurement.write",
    "convert-requisition": "procurement.write",
    "price-order": "procurement.write",
    "send-order": "procurement.write",
    "receive-goods": "procurement.write",
    "match-supplier-invoice": "procurement.write",
    "approve-supplier-invoice": "procurement.write",
    "procurement-report": "report.view",
}


def parse_deliveries(text: str) -> list[tuple[int, int, int]]:
    """Parse ``line:received:rejected`` triples separated by commas."""
    deliveries: list[tuple[int, int, int]] = []
    for part in text.split(","):
        fields = part.strip().split(":")
        if len(fields) != 3:
            raise ValidationError(f"delivery {part!r} must be line-id:received:rejected")
        try:
            line_id, received, rejected = (int(field) for field in fields)
        except ValueError:
            raise ValidationError(f"delivery {part!r} must hold whole numbers") from None
        deliveries.append((line_id, received, rejected))
    return deliveries


def _add_requisition_ops(subparsers: SubParsers) -> None:
    submit = subparsers.add_parser("submit-requisition", help="submit a draft requisition")
    submit.add_argument("--requisition-id", type=int, required=True)
    submit.set_defaults(
        handler=lambda store, reg, args: submit_requisition(
            store, reg, args.requisition_id, actor=args.actor
        )
    )
    approve = subparsers.add_parser("approve-requisition", help="approve at an approval tier")
    approve.add_argument("--requisition-id", type=int, required=True)
    approve.add_argument("--tier", required=True)
    approve.set_defaults(
        handler=lambda store, reg, args: approve_requisition(
            store, reg, args.requisition_id, tier=args.tier, actor=args.actor
        )
    )
    convert = subparsers.add_parser("convert-requisition", help="convert to a purchase order")
    convert.add_argument("--requisition-id", type=int, required=True)
    convert.add_argument("--code", required=True)
    convert.add_argument("--party-id", type=int, required=True)
    convert.add_argument("--ordered-on", required=True, help="ISO date")
    convert.add_argument("--promised-on", required=True, help="ISO date")
    convert.add_argument("--tax-bp", type=int, default=0)
    convert.set_defaults(
        handler=lambda store, reg, args: _converted(store, reg, args),
    )


def _converted(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    result = convert_requisition(
        store,
        reg,
        args.requisition_id,
        code=args.code,
        party_id=args.party_id,
        ordered_on=args.ordered_on,
        promised_on=args.promised_on,
        tax_bp=args.tax_bp,
        actor=args.actor,
    )
    totals = result["totals"]
    return {
        "order": result["order"],
        "lines": result["lines"],
        "totals": asdict(totals) if isinstance(totals, OrderTotals) else totals,
    }
