"""Timber CLI commands: lots, checks, chipping, shipments.

Entity groups cover record CRUD for the eight timber
entities; the commands here run the gated operations on top.
Write commands need the ``timber.write`` permission; the
combined report is a read.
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
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_dispatch import (
    assess_timber_target,
    close_timber_target,
    deliver_biomass_shipment,
    dispatch_biomass_shipment,
    void_biomass_shipment,
)
from sortmark.timber_ops import (
    receive_timber_lot,
    record_contamination_check,
    run_chip,
    start_chip_batch,
    void_chip_batch,
)
from sortmark.timber_reports import timber_report

TIMBER_COMMAND_PERMISSIONS = {
    "receive-timber-lot": "timber.write",
    "record-contamination-check": "timber.write",
    "start-chip-batch": "timber.write",
    "void-chip-batch": "timber.write",
    "run-chip": "timber.write",
    "dispatch-biomass-shipment": "timber.write",
    "deliver-biomass-shipment": "timber.write",
    "void-biomass-shipment": "timber.write",
    "assess-timber-target": "timber.write",
    "close-timber-target": "timber.write",
    "timber-report": "report.view",
}


def _timber_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return timber_report(store, reg, on_date=args.on)


def add_timber_commands(subparsers: SubParsers) -> None:
    """Register timber domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-timber-lot",
        "receive a timber lot and judge it against its source",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--source-id", kind=int, required=True),
            CommandArg("--supplier", required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--gross-g", kind=int, required=True),
            CommandArg("--tare-g", kind=int, default=0),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--paint-bp", kind=int, default=0),
            CommandArg("--treatment-bp", kind=int, default=0),
        ),
        call_handler(
            receive_timber_lot,
            "code",
            "facility_id",
            "source_id",
            "supplier",
            "received_on",
            "gross_g",
            "tare_g",
            "moisture_bp",
            "contamination_bp",
            "paint_bp",
            "treatment_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "record-contamination-check",
        "record a picked-sample check on a lot or chip lot",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--checked-on", required=True, help_text="ISO date"),
            CommandArg("--tester", required=True),
            CommandArg("--sample-wet-g", kind=int, required=True),
            CommandArg("--sample-dry-g", kind=int, required=True),
            CommandArg("--contaminant-g", kind=int, default=0),
            CommandArg("--lot-id", kind=int),
            CommandArg("--chip-lot-id", kind=int),
        ),
        call_handler(
            record_contamination_check,
            "code",
            "facility_id",
            "checked_on",
            "tester",
            "sample_wet_g",
            "sample_dry_g",
            "contaminant_g",
            "lot_id",
            "chip_lot_id",
        ),
    )
    add_domain_command(
        subparsers,
        "start-chip-batch",
        "feed an accepted timber lot into the chipper",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--chipped-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--screen-mm", kind=int, default=0),
        ),
        call_handler(
            start_chip_batch,
            "code",
            "facility_id",
            "lot_id",
            "chipped_on",
            "operator",
            "screen_mm",
        ),
    )
    add_domain_command(
        subparsers,
        "void-chip-batch",
        "void a chipping batch and return its lot",
        (CommandArg("--batch-id", kind=int, required=True),),
        id_handler(void_chip_batch, "batch_id"),
    )
    add_domain_command(
        subparsers,
        "run-chip",
        "screen a chip batch into chip and mulch lots",
        (
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--chip-batch-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--chip-lot-code", required=True),
            CommandArg("--mulch-lot-code", required=True),
            CommandArg("--chip-g", kind=int, required=True),
            CommandArg("--mulch-g", kind=int, required=True),
            CommandArg("--fines-g", kind=int, required=True),
            CommandArg("--loss-g", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--ash-bp", kind=int, default=0),
            CommandArg("--colour", default="natural"),
        ),
        call_handler(
            run_chip,
            "facility_id",
            "chip_batch_id",
            "run_on",
            "chip_lot_code",
            "mulch_lot_code",
            "chip_g",
            "mulch_g",
            "fines_g",
            "loss_g",
            "moisture_bp",
            "ash_bp",
            "colour",
        ),
    )
    add_domain_command(
        subparsers,
        "dispatch-biomass-shipment",
        "dispatch a priced chip or mulch shipment from stock",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--product", required=True),
            CommandArg("--stock-lot-id", kind=int, required=True),
            CommandArg("--buyer", required=True),
            CommandArg("--shipped-on", required=True, help_text="ISO date"),
            CommandArg("--net-g", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--price-cents-per-tonne", kind=int),
            CommandArg("--haul-cents", kind=int, default=0),
        ),
        call_handler(
            dispatch_biomass_shipment,
            "code",
            "facility_id",
            "product",
            "stock_lot_id",
            "buyer",
            "shipped_on",
            "net_g",
            "moisture_bp",
            "contamination_bp",
            "price_cents_per_tonne",
            "haul_cents",
        ),
    )
    add_domain_command(
        subparsers,
        "deliver-biomass-shipment",
        "mark a dispatched biomass shipment delivered",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(deliver_biomass_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "void-biomass-shipment",
        "void a dispatched shipment and return its weight",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(void_biomass_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "assess-timber-target",
        "assess a timber target from accepted lots in period",
        (CommandArg("--target-id", kind=int, required=True),),
        id_handler(assess_timber_target, "target_id"),
    )
    add_domain_command(
        subparsers,
        "close-timber-target",
        "close an open timber target",
        (CommandArg("--target-id", kind=int, required=True),),
        id_handler(close_timber_target, "target_id"),
    )
    add_domain_command(
        subparsers,
        "timber-report",
        "timber lot stock shipment and target report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _timber_report,
    )
