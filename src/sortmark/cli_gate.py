"""Gate CLI commands: vehicle check-in/out, visitors and passes.

Gate-facing operational commands split out of ``cli_ops``; every
handler returns JSON-serialisable data and records ``--actor`` in
the audit log through the domain functions.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.gate import (
    check_in_vehicle,
    check_out_vehicle,
    issue_gate_pass,
    revoke_gate_pass,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.visitors import sign_in_visitor, sign_out_visitor


def _check_in_vehicle(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return check_in_vehicle(
        store,
        registry,
        args.vehicle_id,
        args.facility_id,
        gross_kg=args.gross_kg,
        at=args.at,
        pass_id=args.pass_id,
        actor=args.actor,
    )


def add_gate_commands(subparsers: SubParsers) -> None:
    """Register gate domain commands on the parser."""
    add_domain_command(
        subparsers,
        "check-in-vehicle",
        "check a vehicle in",
        (
            CommandArg("--vehicle-id", kind=int, required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--at", required=True, help_text="ISO datetime"),
            CommandArg("--pass-id", kind=int),
        ),
        _check_in_vehicle,
    )
    add_domain_command(
        subparsers,
        "check-out-vehicle",
        "check a vehicle out",
        (
            CommandArg("--vehicle-id", kind=int, required=True),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--at", required=True, help_text="ISO datetime"),
        ),
        id_handler(check_out_vehicle, "vehicle_id", "gross_kg", "at"),
    )
    add_domain_command(
        subparsers,
        "sign-in-visitor",
        "sign an expected visitor in",
        (
            CommandArg("--visitor-id", kind=int, required=True),
            CommandArg("--at", required=True, help_text="ISO datetime"),
        ),
        id_handler(sign_in_visitor, "visitor_id", "at"),
    )
    add_domain_command(
        subparsers,
        "sign-out-visitor",
        "sign a visitor out",
        (
            CommandArg("--visitor-id", kind=int, required=True),
            CommandArg("--at", required=True, help_text="ISO datetime"),
        ),
        id_handler(sign_out_visitor, "visitor_id", "at"),
    )
    add_domain_command(
        subparsers,
        "issue-gate-pass",
        "issue a drafted gate pass",
        (
            CommandArg("--pass-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(issue_gate_pass, "pass_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "revoke-gate-pass",
        "revoke a gate pass",
        (CommandArg("--pass-id", kind=int, required=True),),
        id_handler(revoke_gate_pass, "pass_id"),
    )
