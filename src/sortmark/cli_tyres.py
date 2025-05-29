"""Tyre CLI commands: lots, shredding, crumb, shipments, targets.

Entity groups cover record CRUD for the eight tyre
entities; the commands here run the gated operations on top.
Write commands need the ``tyres.write`` permission; the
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
from sortmark.tyres import receive_tyre_lot
from sortmark.tyres_ops import (
    assess_tyre_target,
    dispatch_rubber_shipment,
    plan_rubber_shipment,
    produce_crumb_lot,
    set_tyre_target,
    shred_tyre_lot,
)
from sortmark.tyres_reports import tyres_report

TYRES_COMMAND_PERMISSIONS = {
    "receive-tyre-lot": "tyres.write",
    "shred-tyre-lot": "tyres.write",
    "produce-crumb-lot": "tyres.write",
    "plan-rubber-shipment": "tyres.write",
    "dispatch-rubber-shipment": "tyres.write",
    "set-tyre-target": "tyres.write",
    "assess-tyre-target": "tyres.write",
    "tyres-report": "report.view",
}


def _tyres_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return tyres_report(store, reg, facility_id=args.facility_id)


def add_tyres_commands(subparsers: SubParsers) -> None:
    """Register tyre domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-tyre-lot",
        "receive a tyre lot against an active tyre source",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--source-id", kind=int, required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--tyre-count", kind=int, required=True),
            CommandArg("--gross-grams", kind=int, required=True),
            CommandArg("--wear-bp", kind=int, required=True),
            CommandArg("--party-id", kind=int),
        ),
        call_handler(
            receive_tyre_lot,
            "code",
            "facility_id",
            "source_id",
            "received_on",
            "tyre_count",
            "gross_grams",
            "wear_bp",
            "party_id",
        ),
    )
    add_domain_command(
        subparsers,
        "shred-tyre-lot",
        "shred a graded lot into crumb steel and fluff lots",
        (
            CommandArg("--code", required=True),
            CommandArg("--crumb-code", required=True),
            CommandArg("--steel-code", required=True),
            CommandArg("--fluff-code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--tyre-lot-id", kind=int, required=True),
            CommandArg("--shredded-on", required=True, help_text="ISO date"),
            CommandArg("--input-grams", kind=int, required=True),
            CommandArg("--crumb-grams", kind=int, required=True),
            CommandArg("--steel-grams", kind=int, required=True),
            CommandArg("--fluff-grams", kind=int, required=True),
            CommandArg("--minutes", kind=int, required=True),
            CommandArg("--mesh-size", kind=int, required=True),
            CommandArg("--crumb-purity-bp", kind=int, required=True),
            CommandArg("--steel-purity-bp", kind=int, required=True),
            CommandArg("--fluff-moisture-bp", kind=int, required=True),
        ),
        call_handler(
            shred_tyre_lot,
            "code",
            "crumb_code",
            "steel_code",
            "fluff_code",
            "facility_id",
            "tyre_lot_id",
            "shredded_on",
            "input_grams",
            "crumb_grams",
            "steel_grams",
            "fluff_grams",
            "minutes",
            "mesh_size",
            "crumb_purity_bp",
            "steel_purity_bp",
            "fluff_moisture_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "produce-crumb-lot",
        "produce a crumb lot priced by an active source",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--source-id", kind=int, required=True),
            CommandArg("--produced-on", required=True, help_text="ISO date"),
            CommandArg("--weight-grams", kind=int, required=True),
            CommandArg("--mesh-size", kind=int, required=True),
            CommandArg("--purity-bp", kind=int, required=True),
            CommandArg("--shred-batch-id", kind=int),
        ),
        call_handler(
            produce_crumb_lot,
            "code",
            "facility_id",
            "source_id",
            "produced_on",
            "weight_grams",
            "mesh_size",
            "purity_bp",
            "shred_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "plan-rubber-shipment",
        "plan a shipment against a stored crumb lot",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--planned-on", required=True, help_text="ISO date"),
            CommandArg("--weight-grams", kind=int, required=True),
            CommandArg("--price-cents-per-kg", kind=int, required=True),
            CommandArg(
                "--product-kind",
                default="crumb",
                choices=("crumb", "steel_wire", "textile_fluff", "whole_tyre"),
            ),
            CommandArg("--crumb-lot-id", kind=int),
            CommandArg("--party-id", kind=int),
        ),
        call_handler(
            plan_rubber_shipment,
            "code",
            "facility_id",
            "planned_on",
            "weight_grams",
            "price_cents_per_kg",
            "product_kind",
            "crumb_lot_id",
            "party_id",
        ),
    )
    add_domain_command(
        subparsers,
        "dispatch-rubber-shipment",
        "dispatch a shipment with its crumb lot",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(dispatch_rubber_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "set-tyre-target",
        "set a usable grams recovery target for a period",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--period-start", required=True, help_text="ISO date"),
            CommandArg("--period-days", kind=int, required=True),
            CommandArg("--target-grams", kind=int, required=True),
        ),
        call_handler(
            set_tyre_target,
            "code",
            "facility_id",
            "label",
            "period_start",
            "period_days",
            "target_grams",
        ),
    )
    add_domain_command(
        subparsers,
        "assess-tyre-target",
        "close a target on usable grams received in period",
        (CommandArg("--target-id", kind=int, required=True),),
        id_handler(assess_tyre_target, "target_id"),
    )
    add_domain_command(
        subparsers,
        "tyres-report",
        "tyre and rubber recycling report",
        (CommandArg("--facility-id", kind=int),),
        _tyres_report,
    )
