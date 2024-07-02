"""Commercial CLI commands: payments, settlements and invoicing.

Money-facing operational commands split out of ``cli_ops``; every
handler returns JSON-serialisable data and records ``--actor`` in
the audit log through the domain functions.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, call_handler
from sortmark.invoicing import invoice_for_shipment
from sortmark.payments import allocate_payment, apply_credit_note
from sortmark.settlements import build_settlement
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _add_allocate_payment(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "allocate-payment",
        "allocate a payment oldest-first across open invoices",
        (
            CommandArg("--code-prefix", required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--amount-cents", kind=int, required=True),
            CommandArg("--method", default="bank_transfer"),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--reference", default=""),
        ),
        call_handler(
            allocate_payment,
            "code_prefix",
            "party_id",
            "amount_cents",
            "method",
            "received_on",
            "reference",
        ),
    )


def _add_build_settlement(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "build-settlement",
        "build a settlement from delivered shipments",
        (
            CommandArg("--code", required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--period-start", required=True, help_text="ISO date"),
            CommandArg("--period-end", required=True, help_text="ISO date"),
            CommandArg("--base-cents-per-tonne", kind=int, required=True),
            CommandArg("--movement-bp", kind=int, default=0),
            CommandArg("--cap-bp", kind=int),
            CommandArg("--floor-bp", kind=int),
            CommandArg("--deduction-rate-bp", kind=int, default=0),
            CommandArg("--deduction-flat-cents", kind=int, default=0),
        ),
        call_handler(
            build_settlement,
            "code",
            "party_id",
            "material_id",
            "period_start",
            "period_end",
            "base_cents_per_tonne",
            "movement_bp",
            "cap_bp",
            "floor_bp",
            "deduction_rate_bp",
            "deduction_flat_cents",
        ),
    )


def _add_invoice_shipment(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "invoice-shipment",
        "invoice a priced shipment",
        (
            CommandArg("--code", required=True),
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--tax-bp", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
        ),
        call_handler(invoice_for_shipment, "code", "shipment_id", "tax_bp", "issued_on"),
    )


def _apply_credit_note(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return apply_credit_note(
        store, registry, args.credit_note_id, args.invoice_id, args.amount_cents, actor=args.actor
    )


def _add_apply_credit_note(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "apply-credit-note",
        "apply a credit note to an invoice",
        (
            CommandArg("--credit-note-id", kind=int, required=True),
            CommandArg("--invoice-id", kind=int, required=True),
            CommandArg("--amount-cents", kind=int),
        ),
        _apply_credit_note,
    )


def add_commercial_commands(subparsers: SubParsers) -> None:
    """Register commercial domain commands on the parser."""
    _add_allocate_payment(subparsers)
    _add_build_settlement(subparsers)
    _add_invoice_shipment(subparsers)
    _add_apply_credit_note(subparsers)
