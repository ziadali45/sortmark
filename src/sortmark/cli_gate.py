"""Gate CLI commands: vehicle check-in/out, visitors and passes.

Gate-facing operational commands split out of ``cli_ops``; every
handler returns JSON-serialisable data and records ``--actor`` in
the audit log through the domain functions.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
from sortmark.gate import (
    check_in_vehicle,
    check_out_vehicle,
    issue_gate_pass,
    revoke_gate_pass,
)
from sortmark.visitors import sign_in_visitor, sign_out_visitor


def add_gate_commands(subparsers: SubParsers) -> None:
    """Register gate domain commands on the parser."""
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
