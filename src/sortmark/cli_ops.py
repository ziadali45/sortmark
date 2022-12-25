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

from sortmark.gate import (
    check_in_vehicle,
    check_out_vehicle,
    issue_gate_pass,
    revoke_gate_pass,
    sign_in_visitor,
    sign_out_visitor,
)
from sortmark.invoicing import invoice_for_shipment
from sortmark.payments import allocate_payment, apply_credit_note
from sortmark.people import activate_user, deactivate_user, suspend_user
from sortmark.settlements import build_settlement
from sortmark.shifts import schedule_shift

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


def _add_schedule_shift(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("schedule-shift", help="roster a shift with overlap checks")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--user-id", type=int, required=True)
    cmd.add_argument("--facility-id", type=int, required=True)
    cmd.add_argument("--line-id", type=int, default=None)
    cmd.add_argument("--shift-date", required=True, help="ISO date")
    cmd.add_argument("--start-minute", type=int, required=True)
    cmd.add_argument("--end-minute", type=int, required=True)
    cmd.add_argument("--break-minutes", type=int, default=0)
    cmd.add_argument("--kind", default="early")
    cmd.set_defaults(
        handler=lambda store, reg, args: schedule_shift(
            store,
            reg,
            {
                "code": args.code,
                "user_id": args.user_id,
                "facility_id": args.facility_id,
                "line_id": args.line_id,
                "shift_date": args.shift_date,
                "start_minute": args.start_minute,
                "end_minute": args.end_minute,
                "break_minutes": args.break_minutes,
                "kind": args.kind,
            },
            actor=args.actor,
        )
    )


def _add_gate_ops(subparsers: SubParsers) -> None:
    check_in = subparsers.add_parser("check-in-vehicle", help="check a vehicle in")
    check_in.add_argument("--vehicle-id", type=int, required=True)
    check_in.add_argument("--facility-id", type=int, required=True)
    check_in.add_argument("--gross-kg", type=int, required=True)
    check_in.add_argument("--at", required=True, help="ISO datetime")
    check_in.add_argument("--pass-id", type=int, default=None)
    check_in.set_defaults(
        handler=lambda store, reg, args: check_in_vehicle(
            store,
            reg,
            args.vehicle_id,
            args.facility_id,
            gross_kg=args.gross_kg,
            at=args.at,
            pass_id=args.pass_id,
            actor=args.actor,
        )
    )
    check_out = subparsers.add_parser("check-out-vehicle", help="check a vehicle out")
    check_out.add_argument("--vehicle-id", type=int, required=True)
    check_out.add_argument("--gross-kg", type=int, required=True)
    check_out.add_argument("--at", required=True, help="ISO datetime")
    check_out.set_defaults(
        handler=lambda store, reg, args: check_out_vehicle(
            store, reg, args.vehicle_id, gross_kg=args.gross_kg, at=args.at, actor=args.actor
        )
    )
    for name, func, help_text in (
        ("sign-in-visitor", sign_in_visitor, "sign an expected visitor in"),
        ("sign-out-visitor", sign_out_visitor, "sign a visitor out"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--visitor-id", type=int, required=True)
        cmd.add_argument("--at", required=True, help="ISO datetime")
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(
                store, reg, args.visitor_id, at=args.at, actor=args.actor
            )
        )
    issue = subparsers.add_parser("issue-gate-pass", help="issue a drafted gate pass")
    issue.add_argument("--pass-id", type=int, required=True)
    issue.add_argument("--on", required=True, help="ISO date")
    issue.set_defaults(
        handler=lambda store, reg, args: issue_gate_pass(
            store, reg, args.pass_id, on_date=args.on, actor=args.actor
        )
    )
    revoke = subparsers.add_parser("revoke-gate-pass", help="revoke a gate pass")
    revoke.add_argument("--pass-id", type=int, required=True)
    revoke.set_defaults(
        handler=lambda store, reg, args: revoke_gate_pass(
            store, reg, args.pass_id, actor=args.actor
        )
    )


def _add_user_ops(subparsers: SubParsers) -> None:
    for name, func, help_text in (
        ("activate-user", activate_user, "activate a user holding an active role"),
        ("suspend-user", suspend_user, "suspend a user (not the last admin)"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--user-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(store, reg, args.user_id, actor=args.actor)
        )
    deactivate = subparsers.add_parser(
        "deactivate-user", help="deactivate a user and revoke all roles"
    )
    deactivate.add_argument("--user-id", type=int, required=True)
    deactivate.add_argument("--on", required=True, help="ISO date")
    deactivate.set_defaults(
        handler=lambda store, reg, args: deactivate_user(
            store, reg, args.user_id, on_date=args.on, actor=args.actor
        )
    )


def add_ops_commands(subparsers: SubParsers) -> None:
    """Register operational domain commands on the parser."""
    _add_allocate_payment(subparsers)
    _add_build_settlement(subparsers)
    _add_invoice_shipment(subparsers)
    _add_apply_credit_note(subparsers)
    _add_schedule_shift(subparsers)
    _add_gate_ops(subparsers)
    _add_user_ops(subparsers)
