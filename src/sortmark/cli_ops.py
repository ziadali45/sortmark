"""Operational CLI commands that run the rich domain logic.

Entity groups (``cli_common``) cover record CRUD; the commands here
and in ``cli_domain`` are where money, people, gate, residue and
environment rules actually execute, so nothing in the domain layer
is library-only. Every handler returns JSON-serialisable data and
records ``--actor`` in the audit log through the domain functions.
"""

from __future__ import annotations

import argparse
from typing import TypeAlias

from sortmark.invoicing import invoice_for_shipment
from sortmark.payments import allocate_payment, apply_credit_note
from sortmark.settlements import build_settlement

SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def _add_allocate_payment(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser(
        "allocate-payment", help="allocate a payment oldest-first across open invoices"
    )
    cmd.add_argument("--code-prefix", required=True)
    cmd.add_argument("--party-id", type=int, required=True)
    cmd.add_argument("--amount-cents", type=int, required=True)
    cmd.add_argument("--method", default="bank_transfer")
    cmd.add_argument("--received-on", required=True, help="ISO date")
    cmd.add_argument("--reference", default="")
    cmd.set_defaults(
        handler=lambda store, reg, args: allocate_payment(
            store,
            reg,
            code_prefix=args.code_prefix,
            party_id=args.party_id,
            amount_cents=args.amount_cents,
            method=args.method,
            received_on=args.received_on,
            reference=args.reference,
            actor=args.actor,
        )
    )


def _add_build_settlement(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser(
        "build-settlement", help="build a settlement from delivered shipments"
    )
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--party-id", type=int, required=True)
    cmd.add_argument("--material-id", type=int, required=True)
    cmd.add_argument("--period-start", required=True, help="ISO date")
    cmd.add_argument("--period-end", required=True, help="ISO date")
    cmd.add_argument("--base-cents-per-tonne", type=int, required=True)
    cmd.add_argument("--movement-bp", type=int, default=0)
    cmd.add_argument("--cap-bp", type=int, default=None)
    cmd.add_argument("--floor-bp", type=int, default=None)
    cmd.add_argument("--deduction-rate-bp", type=int, default=0)
    cmd.add_argument("--deduction-flat-cents", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: build_settlement(
            store,
            reg,
            code=args.code,
            party_id=args.party_id,
            material_id=args.material_id,
            period_start=args.period_start,
            period_end=args.period_end,
            base_cents_per_tonne=args.base_cents_per_tonne,
            movement_bp=args.movement_bp,
            cap_bp=args.cap_bp,
            floor_bp=args.floor_bp,
            deduction_rate_bp=args.deduction_rate_bp,
            deduction_flat_cents=args.deduction_flat_cents,
            actor=args.actor,
        )
    )


def _add_invoice_shipment(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("invoice-shipment", help="invoice a priced shipment")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--shipment-id", type=int, required=True)
    cmd.add_argument("--tax-bp", type=int, required=True)
    cmd.add_argument("--issued-on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: invoice_for_shipment(
            store,
            reg,
            code=args.code,
            shipment_id=args.shipment_id,
            tax_bp=args.tax_bp,
            issued_on=args.issued_on,
            actor=args.actor,
        )
    )


def _add_apply_credit_note(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("apply-credit-note", help="apply a credit note to an invoice")
    cmd.add_argument("--credit-note-id", type=int, required=True)
    cmd.add_argument("--invoice-id", type=int, required=True)
    cmd.add_argument("--amount-cents", type=int, default=None)
    cmd.set_defaults(
        handler=lambda store, reg, args: apply_credit_note(
            store,
            reg,
            args.credit_note_id,
            args.invoice_id,
            args.amount_cents,
            actor=args.actor,
        )
    )


def add_ops_commands(subparsers: SubParsers) -> None:
    """Register operational domain commands on the parser."""
    _add_allocate_payment(subparsers)
    _add_build_settlement(subparsers)
    _add_invoice_shipment(subparsers)
    _add_apply_credit_note(subparsers)
