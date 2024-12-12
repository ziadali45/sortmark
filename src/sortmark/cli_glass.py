"""Glass CLI commands: lots, sorting, checks, feed, shipments.

Entity groups cover record CRUD for the eight glass entities;
the commands here run the gated operations on top. Write
commands need the ``glass.write`` permission; the combined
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
from sortmark.glass_dispatch import (
    close_glass_target,
    deliver_cullet_shipment,
    dispatch_cullet_shipment,
    void_cullet_shipment,
)
from sortmark.glass_ops import (
    feed_furnace_batch,
    receive_cullet_lot,
    record_cullet_check,
    run_colour_sort,
    void_furnace_feed,
)
from sortmark.glass_reports import glass_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

GLASS_COMMAND_PERMISSIONS = {
    "receive-cullet-lot": "glass.write",
    "run-colour-sort": "glass.write",
    "record-cullet-check": "glass.write",
    "feed-furnace-batch": "glass.write",
    "void-furnace-feed": "glass.write",
    "dispatch-cullet-shipment": "glass.write",
    "deliver-cullet-shipment": "glass.write",
    "void-cullet-shipment": "glass.write",
    "close-glass-target": "glass.write",
    "glass-report": "report.view",
}


def _glass_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return glass_report(store, reg, on_date=args.on)


def add_glass_commands(subparsers: SubParsers) -> None:
    """Register glass domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-cullet-lot",
        "receive a cullet lot and judge it at the gate",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--source-id", kind=int, required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--net-kg", kind=int, required=True),
            CommandArg("--clear-bp", kind=int, required=True),
            CommandArg("--green-bp", kind=int, required=True),
            CommandArg("--amber-bp", kind=int, required=True),
            CommandArg("--other-bp", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--moisture-bp", kind=int, default=0),
        ),
        call_handler(
            receive_cullet_lot,
            "code",
            "facility_id",
            "source_id",
            "received_on",
            "net_kg",
            "clear_bp",
            "green_bp",
            "amber_bp",
            "other_bp",
            "contamination_bp",
            "moisture_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "run-colour-sort",
        "run a lot over the optical sorter into a bunker",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--bunker-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--target-colour", required=True),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--accepted-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, required=True),
            CommandArg("--fines-kg", kind=int, required=True),
            CommandArg("--purity-bp", kind=int, required=True),
        ),
        call_handler(
            run_colour_sort,
            "code",
            "facility_id",
            "lot_id",
            "bunker_id",
            "run_on",
            "operator",
            "target_colour",
            "input_kg",
            "accepted_kg",
            "reject_kg",
            "fines_kg",
            "purity_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "record-cullet-check",
        "record a contamination check against a furnace grade",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--checked-on", required=True, help_text="ISO date"),
            CommandArg("--checker", required=True),
            CommandArg("--grade", required=True),
            CommandArg("--ceramic-bp", kind=int, required=True),
            CommandArg("--metal-bp", kind=int, required=True),
            CommandArg("--organic-bp", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--lot-id", kind=int),
            CommandArg("--bunker-id", kind=int),
        ),
        call_handler(
            record_cullet_check,
            "code",
            "facility_id",
            "checked_on",
            "checker",
            "grade",
            "ceramic_bp",
            "metal_bp",
            "organic_bp",
            "moisture_bp",
            "lot_id",
            "bunker_id",
        ),
    )
    add_domain_command(
        subparsers,
        "feed-furnace-batch",
        "feed a bunker drawdown into a furnace batch",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bunker-id", kind=int, required=True),
            CommandArg("--fed-on", required=True, help_text="ISO date"),
            CommandArg("--grade", required=True),
            CommandArg("--net-kg", kind=int, required=True),
            CommandArg("--cullet-share-bp", kind=int, default=10000),
        ),
        call_handler(
            feed_furnace_batch,
            "code",
            "facility_id",
            "bunker_id",
            "fed_on",
            "grade",
            "net_kg",
            "cullet_share_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "void-furnace-feed",
        "void a feed batch and return its bunker weight",
        (CommandArg("--batch-id", kind=int, required=True),),
        id_handler(void_furnace_feed, "batch_id"),
    )
    add_domain_command(
        subparsers,
        "dispatch-cullet-shipment",
        "dispatch a priced cullet shipment from a bunker",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bunker-id", kind=int, required=True),
            CommandArg("--buyer", required=True),
            CommandArg("--grade", required=True),
            CommandArg("--shipped-on", required=True, help_text="ISO date"),
            CommandArg("--net-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--haul-cents", kind=int, default=0),
        ),
        call_handler(
            dispatch_cullet_shipment,
            "code",
            "facility_id",
            "bunker_id",
            "buyer",
            "grade",
            "shipped_on",
            "net_kg",
            "price_cents_per_tonne",
            "contamination_bp",
            "haul_cents",
        ),
    )
    add_domain_command(
        subparsers,
        "deliver-cullet-shipment",
        "mark a dispatched cullet shipment delivered",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(deliver_cullet_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "void-cullet-shipment",
        "void a dispatched shipment and return its weight",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(void_cullet_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "close-glass-target",
        "close a glass recovery target on its actuals",
        (
            CommandArg("--target-id", kind=int, required=True),
            CommandArg("--inbound-kg", kind=int, required=True),
            CommandArg("--recovered-kg", kind=int, required=True),
        ),
        id_handler(close_glass_target, "target_id", "inbound_kg", "recovered_kg"),
    )
    add_domain_command(
        subparsers,
        "glass-report",
        "glass cullet stock sorting shipment and target report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _glass_report,
    )
