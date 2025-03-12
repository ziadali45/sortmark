"""Paper CLI commands: bales, moisture, pulping, shipments.

Entity groups cover record CRUD for the eight paper entities;
the commands here run the gated operations on top. Write
commands need the ``paper.write`` permission; the combined
report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
)
from sortmark.paper_ops import (
    charge_pulper_batch,
    receive_paper_bale,
    record_moisture_test,
)
from sortmark.paper_reports import paper_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

PAPER_COMMAND_PERMISSIONS = {
    "receive-paper-bale": "paper.write",
    "record-moisture-test": "paper.write",
    "charge-pulper-batch": "paper.write",
    "void-pulper-batch": "paper.write",
    "run-repulp": "paper.write",
    "dispatch-paper-shipment": "paper.write",
    "deliver-paper-shipment": "paper.write",
    "void-paper-shipment": "paper.write",
    "remove-reject-load": "paper.write",
    "paper-report": "report.view",
}


def _paper_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return paper_report(store, reg, on_date=args.on)


def add_paper_commands(subparsers: SubParsers) -> None:
    """Register paper domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-paper-bale",
        "receive a paper bale and judge it against its grade",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--grade-id", kind=int, required=True),
            CommandArg("--supplier", required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--gross-g", kind=int, required=True),
            CommandArg("--tare-g", kind=int, default=0),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--prohibitives-bp", kind=int, default=0),
            CommandArg("--outthrow-bp", kind=int, default=0),
        ),
        call_handler(
            receive_paper_bale,
            "code",
            "facility_id",
            "grade_id",
            "supplier",
            "received_on",
            "gross_g",
            "tare_g",
            "moisture_bp",
            "prohibitives_bp",
            "outthrow_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "record-moisture-test",
        "record an oven moisture test on a bale or fibre lot",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--tested-on", required=True, help_text="ISO date"),
            CommandArg("--tester", required=True),
            CommandArg("--sample-wet-g", kind=int, required=True),
            CommandArg("--sample-dry-g", kind=int, required=True),
            CommandArg("--bale-id", kind=int),
            CommandArg("--fibre-lot-id", kind=int),
        ),
        call_handler(
            record_moisture_test,
            "code",
            "facility_id",
            "tested_on",
            "tester",
            "sample_wet_g",
            "sample_dry_g",
            "bale_id",
            "fibre_lot_id",
        ),
    )
    add_domain_command(
        subparsers,
        "charge-pulper-batch",
        "charge an accepted bale into the pulper",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int, required=True),
            CommandArg("--charged-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--water-litres", kind=int, default=0),
        ),
        call_handler(
            charge_pulper_batch,
            "code",
            "facility_id",
            "bale_id",
            "charged_on",
            "operator",
            "water_litres",
        ),
    )
