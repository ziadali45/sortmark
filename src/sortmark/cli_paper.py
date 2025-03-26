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
    id_handler,
)
from sortmark.paper_dispatch import (
    deliver_paper_shipment,
    dispatch_paper_shipment,
    remove_reject_load,
    void_paper_shipment,
)
from sortmark.paper_ops import (
    charge_pulper_batch,
    receive_paper_bale,
    record_moisture_test,
    run_repulp,
    void_pulper_batch,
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
    add_domain_command(
        subparsers,
        "void-pulper-batch",
        "void a charged batch and return its bale",
        (CommandArg("--batch-id", kind=int, required=True),),
        id_handler(void_pulper_batch, "batch_id"),
    )
    add_domain_command(
        subparsers,
        "run-repulp",
        "screen a pulper batch into fibre and rejects",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--pulper-batch-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--fibre-lot-code", required=True),
            CommandArg("--reject-code", required=True),
            CommandArg("--destination", required=True),
            CommandArg("--fibre-g", kind=int, required=True),
            CommandArg("--reject-g", kind=int, required=True),
            CommandArg("--loss-g", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--brightness-bp", kind=int, default=0),
            CommandArg("--disposal-cents-per-tonne", kind=int, default=0),
        ),
        call_handler(
            run_repulp,
            "code",
            "facility_id",
            "pulper_batch_id",
            "run_on",
            "operator",
            "fibre_lot_code",
            "reject_code",
            "destination",
            "fibre_g",
            "reject_g",
            "loss_g",
            "moisture_bp",
            "brightness_bp",
            "disposal_cents_per_tonne",
        ),
    )
    add_domain_command(
        subparsers,
        "dispatch-paper-shipment",
        "dispatch a priced paper shipment from a fibre lot",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--fibre-lot-id", kind=int, required=True),
            CommandArg("--buyer", required=True),
            CommandArg("--shipped-on", required=True, help_text="ISO date"),
            CommandArg("--net-g", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, required=True),
            CommandArg("--prohibitives-bp", kind=int, default=0),
            CommandArg("--price-cents-per-tonne", kind=int),
            CommandArg("--haul-cents", kind=int, default=0),
        ),
        call_handler(
            dispatch_paper_shipment,
            "code",
            "facility_id",
            "fibre_lot_id",
            "buyer",
            "shipped_on",
            "net_g",
            "moisture_bp",
            "prohibitives_bp",
            "price_cents_per_tonne",
            "haul_cents",
        ),
    )
    add_domain_command(
        subparsers,
        "deliver-paper-shipment",
        "mark a dispatched paper shipment delivered",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(deliver_paper_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "void-paper-shipment",
        "void a dispatched shipment and return its weight",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(void_paper_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "remove-reject-load",
        "mark a pending reject load removed",
        (CommandArg("--reject-load-id", kind=int, required=True),),
        id_handler(remove_reject_load, "reject_load_id"),
    )
    add_domain_command(
        subparsers,
        "paper-report",
        "paper bale fibre repulp shipment and reject report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _paper_report,
    )
