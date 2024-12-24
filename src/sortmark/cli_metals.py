"""Scrap metals CLI commands: lots, separation, bales, targets.

Entity groups cover record CRUD for the eight metals
entities; the commands here run the gated operations on top.
Write commands need the ``metals.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.metals import accept_metal_lot, record_eddy_run, record_magnet_run
from sortmark.metals_reports import metals_report
from sortmark.metals_trading import activate_metal_grade, complete_shear_order
from sortmark.specs import SpecRegistry
from sortmark.store import Store

METALS_COMMAND_PERMISSIONS = {
    "accept-metal-lot": "metals.write",
    "record-magnet-run": "metals.write",
    "record-eddy-run": "metals.write",
    "activate-metal-grade": "metals.write",
    "complete-shear-order": "metals.write",
    "bale-metal": "metals.write",
    "advance-metal-bale": "metals.write",
    "close-metal-target": "metals.write",
    "metals-report": "report.view",
}


def _metals_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return metals_report(store, reg, on_date=args.on)


def add_metals_commands(subparsers: SubParsers) -> None:
    """Register metals domain commands on the parser."""
    add_domain_command(
        subparsers,
        "accept-metal-lot",
        "gate and price a scrap lot on moisture and contamination",
        (CommandArg("--lot-id", kind=int, required=True),),
        id_handler(accept_metal_lot, "lot_id"),
    )
    add_domain_command(
        subparsers,
        "record-magnet-run",
        "run an accepted lot over the magnet into ferrous and rest",
        (
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--ferrous-kg", kind=int, required=True),
            CommandArg("--nonferrous-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, default=0),
            CommandArg("--magnet-strength-mt", kind=int, default=0),
        ),
        id_handler(
            record_magnet_run,
            "lot_id",
            "code",
            "run_on",
            "operator",
            "input_kg",
            "ferrous_kg",
            "nonferrous_kg",
            "reject_kg",
            "magnet_strength_mt",
        ),
    )
    add_domain_command(
        subparsers,
        "record-eddy-run",
        "run the non-ferrous fraction over the eddy separator",
        (
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--recovered-kg", kind=int, required=True),
            CommandArg("--residue-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, default=0),
            CommandArg("--rotor-hz", kind=int, default=0),
        ),
        id_handler(
            record_eddy_run,
            "lot_id",
            "code",
            "run_on",
            "operator",
            "input_kg",
            "recovered_kg",
            "residue_kg",
            "reject_kg",
            "rotor_hz",
        ),
    )
    add_domain_command(
        subparsers,
        "activate-metal-grade",
        "activate a draft grade, pricing it from its band if unset",
        (CommandArg("--grade-id", kind=int, required=True),),
        id_handler(activate_metal_grade, "grade_id"),
    )
    add_domain_command(
        subparsers,
        "complete-shear-order",
        "complete a shear order with yield and scrap shares",
        (
            CommandArg("--order-id", kind=int, required=True),
            CommandArg("--output-kg", kind=int, required=True),
            CommandArg("--scrap-kg", kind=int, default=0),
        ),
        id_handler(complete_shear_order, "order_id", "output_kg", "scrap_kg"),
    )
