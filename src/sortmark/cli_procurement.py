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

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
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


def _procurement_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "open_orders": open_orders(store, reg),
        "overdue_deliveries": overdue_deliveries(store, reg, on_date=args.on),
        "requisition_pipeline": requisition_pipeline(store, reg),
        "supplier_spend": supplier_spend(store, reg),
        "invoice_exceptions": invoice_exceptions(store, reg),
        "invoice_ageing": invoice_ageing(store, reg, as_of=args.on),
        "receipt_summary": receipt_summary(store, reg),
    }


def add_procurement_commands(subparsers: SubParsers) -> None:
    """Register procurement domain commands on the parser."""
    add_domain_command(
        subparsers,
        "submit-requisition",
        "submit a draft requisition",
        (CommandArg("--requisition-id", kind=int, required=True),),
        id_handler(submit_requisition, "requisition_id"),
    )
    add_domain_command(
        subparsers,
        "approve-requisition",
        "approve at an approval tier",
        (
            CommandArg("--requisition-id", kind=int, required=True),
            CommandArg("--tier", required=True),
        ),
        id_handler(approve_requisition, "requisition_id", "tier"),
    )
    add_domain_command(
        subparsers,
        "convert-requisition",
        "convert to a purchase order",
        (
            CommandArg("--requisition-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--ordered-on", required=True, help_text="ISO date"),
            CommandArg("--promised-on", required=True, help_text="ISO date"),
            CommandArg("--tax-bp", kind=int, default=0),
        ),
        _converted,
    )
    add_domain_command(
        subparsers,
        "price-order",
        "reprice a draft order from its lines",
        (CommandArg("--order-id", kind=int, required=True),),
        id_handler(price_order, "order_id"),
    )
    add_domain_command(
        subparsers,
        "send-order",
        "send a priced draft order",
        (CommandArg("--order-id", kind=int, required=True),),
        id_handler(send_order, "order_id"),
    )
    add_domain_command(
        subparsers,
        "receive-goods",
        "post a goods receipt",
        (
            CommandArg("--order-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--receiver", required=True),
            CommandArg("--deliveries", required=True, help_text="line-id:received:rejected,..."),
            CommandArg("--delivery-ref", default=""),
        ),
        _received,
    )
    add_domain_command(
        subparsers,
        "match-supplier-invoice",
        "three-way match an invoice",
        (
            CommandArg("--invoice-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--matched-on", required=True, help_text="ISO date"),
            CommandArg("--tolerance-bp", kind=int, default=100),
        ),
        _matched,
    )
    add_domain_command(
        subparsers,
        "approve-supplier-invoice",
        "approve a matched invoice for payment",
        (CommandArg("--invoice-id", kind=int, required=True),),
        id_handler(approve_supplier_invoice, "invoice_id"),
    )
    add_domain_command(
        subparsers,
        "procurement-report",
        "procurement report",
        (CommandArg("--on", required=True, help_text="ISO date for overdue and ageing rows"),),
        _procurement_report,
    )
