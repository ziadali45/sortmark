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
    MatchDecision,
    OrderTotals,
    approve_requisition,
    approve_supplier_invoice,
    convert_requisition,
    match_supplier_invoice,
    price_order,
    receive_goods,
    send_order,
    submit_requisition,
)
from sortmark.procurement_reports import (
    invoice_ageing,
    invoice_exceptions,
    open_orders,
    overdue_deliveries,
    receipt_summary,
    requisition_pipeline,
    supplier_spend,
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


def _add_order_ops(subparsers: SubParsers) -> None:
    price = subparsers.add_parser("price-order", help="reprice a draft order from its lines")
    price.add_argument("--order-id", type=int, required=True)
    price.set_defaults(
        handler=lambda store, reg, args: price_order(store, reg, args.order_id, actor=args.actor)
    )
    send = subparsers.add_parser("send-order", help="send a priced draft order")
    send.add_argument("--order-id", type=int, required=True)
    send.set_defaults(
        handler=lambda store, reg, args: send_order(store, reg, args.order_id, actor=args.actor)
    )
    receive = subparsers.add_parser("receive-goods", help="post a goods receipt")
    receive.add_argument("--order-id", type=int, required=True)
    receive.add_argument("--code", required=True)
    receive.add_argument("--received-on", required=True, help="ISO date")
    receive.add_argument("--receiver", required=True)
    receive.add_argument("--deliveries", required=True, help="line-id:received:rejected,...")
    receive.add_argument("--delivery-ref", default="")
    receive.set_defaults(handler=lambda store, reg, args: _received(store, reg, args))


def _received(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return receive_goods(
        store,
        reg,
        args.order_id,
        code=args.code,
        received_on=args.received_on,
        receiver=args.receiver,
        deliveries=parse_deliveries(args.deliveries),
        delivery_ref=args.delivery_ref,
        actor=args.actor,
    )


def _add_invoice_ops(subparsers: SubParsers) -> None:
    match = subparsers.add_parser("match-supplier-invoice", help="three-way match an invoice")
    match.add_argument("--invoice-id", type=int, required=True)
    match.add_argument("--code", required=True)
    match.add_argument("--matched-on", required=True, help="ISO date")
    match.add_argument("--tolerance-bp", type=int, default=100)
    match.set_defaults(handler=lambda store, reg, args: _matched(store, reg, args))
    approve = subparsers.add_parser(
        "approve-supplier-invoice", help="approve a matched invoice for payment"
    )
    approve.add_argument("--invoice-id", type=int, required=True)
    approve.set_defaults(
        handler=lambda store, reg, args: approve_supplier_invoice(
            store, reg, args.invoice_id, actor=args.actor
        )
    )


def _matched(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    result = match_supplier_invoice(
        store,
        reg,
        args.invoice_id,
        code=args.code,
        matched_on=args.matched_on,
        tolerance_bp=args.tolerance_bp,
        actor=args.actor,
    )
    decision = result["decision"]
    return {
        "match": result["match"],
        "invoice": result["invoice"],
        "decision": asdict(decision) if isinstance(decision, MatchDecision) else decision,
    }


def _add_report(subparsers: SubParsers) -> None:
    report = subparsers.add_parser("procurement-report", help="procurement report")
    report.add_argument("--on", required=True, help="ISO date for overdue and ageing rows")
    report.set_defaults(
        handler=lambda store, reg, args: {
            "open_orders": open_orders(store, reg),
            "overdue_deliveries": overdue_deliveries(store, reg, on_date=args.on),
            "requisition_pipeline": requisition_pipeline(store, reg),
            "supplier_spend": supplier_spend(store, reg),
            "invoice_exceptions": invoice_exceptions(store, reg),
            "invoice_ageing": invoice_ageing(store, reg, as_of=args.on),
            "receipt_summary": receipt_summary(store, reg),
        }
    )


def add_procurement_commands(subparsers: SubParsers) -> None:
    """Register procurement domain commands on the parser."""
    _add_requisition_ops(subparsers)
    _add_order_ops(subparsers)
    _add_invoice_ops(subparsers)
    _add_report(subparsers)
