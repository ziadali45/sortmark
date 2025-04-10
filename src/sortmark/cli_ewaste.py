"""E-waste CLI commands: gate, dismantle, lots, certs, report.

Entity groups cover record CRUD for the eight e-waste
entities; the commands here run the gated operations on top.
Write commands need the ``ewaste.write`` permission; the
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
from sortmark.domain_ewaste import BOARD_GRADES, CABLE_TYPES
from sortmark.ewaste_ops import (
    accept_device_intake,
    book_cable_lot,
    book_circuit_board_lot,
    classify_battery_lot,
    complete_dismantle_batch,
    dispatch_ewaste_shipment,
    issue_destruction_cert,
    manifest_hazardous_component,
)
from sortmark.ewaste_reports import ewaste_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

EWASTE_COMMAND_PERMISSIONS = {
    "accept-device-intake": "ewaste.write",
    "complete-dismantle-batch": "ewaste.write",
    "book-circuit-board-lot": "ewaste.write",
    "classify-battery-lot": "ewaste.write",
    "book-cable-lot": "ewaste.write",
    "manifest-hazardous-component": "ewaste.write",
    "dispatch-ewaste-shipment": "ewaste.write",
    "issue-data-destruction-cert": "ewaste.write",
    "ewaste-report": "report.view",
}


def _ewaste_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return ewaste_report(store, reg, on_date=args.on)


def add_ewaste_commands(subparsers: SubParsers) -> None:
    """Register e-waste domain commands on the parser."""
    add_domain_command(
        subparsers,
        "accept-device-intake",
        "gate and value a device intake on hazard and contamination",
        (CommandArg("--intake-id", kind=int, required=True),),
        id_handler(accept_device_intake, "intake_id"),
    )
    add_domain_command(
        subparsers,
        "complete-dismantle-batch",
        "complete a dismantle batch with recovered yield",
        (
            CommandArg("--batch-id", kind=int, required=True),
            CommandArg("--recovered-grams", kind=int, required=True),
            CommandArg("--residue-grams", kind=int, default=0),
            CommandArg("--hazardous-grams", kind=int, default=0),
            CommandArg("--units-processed", kind=int, default=0),
        ),
        id_handler(
            complete_dismantle_batch,
            "batch_id",
            "recovered_grams",
            "residue_grams",
            "hazardous_grams",
            "units_processed",
        ),
    )
    add_domain_command(
        subparsers,
        "book-circuit-board-lot",
        "book a circuit-board lot priced by grade",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--grade", required=True, choices=BOARD_GRADES),
            CommandArg("--grams", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--price-cents-per-kg", kind=int, default=0),
            CommandArg("--dismantle-batch-id", kind=int),
        ),
        call_handler(
            book_circuit_board_lot,
            "code",
            "facility_id",
            "label",
            "grade",
            "grams",
            "contamination_bp",
            "price_cents_per_kg",
            "dismantle_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "classify-battery-lot",
        "classify a battery lot hazard band and disposal fee",
        (CommandArg("--lot-id", kind=int, required=True),),
        id_handler(classify_battery_lot, "lot_id"),
    )
    add_domain_command(
        subparsers,
        "book-cable-lot",
        "book a cable lot valued on its metal content",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--cable-type", required=True, choices=CABLE_TYPES),
            CommandArg("--grams", kind=int, required=True),
            CommandArg("--copper-bp", kind=int, default=0),
            CommandArg("--insulation-bp", kind=int, default=0),
            CommandArg("--dismantle-batch-id", kind=int),
        ),
        call_handler(
            book_cable_lot,
            "code",
            "facility_id",
            "label",
            "cable_type",
            "grams",
            "copper_bp",
            "insulation_bp",
            "dismantle_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "manifest-hazardous-component",
        "manifest a hazardous component at its disposal rate",
        (CommandArg("--component-id", kind=int, required=True),),
        id_handler(manifest_hazardous_component, "component_id"),
    )
    add_domain_command(
        subparsers,
        "dispatch-ewaste-shipment",
        "dispatch a planned shipment at its net value",
        (
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--shipped-on", help_text="ISO date"),
        ),
        id_handler(dispatch_ewaste_shipment, "shipment_id", "shipped_on"),
    )
    add_domain_command(
        subparsers,
        "issue-data-destruction-cert",
        "issue a draft destruction certificate at its exact fee",
        (CommandArg("--cert-id", kind=int, required=True),),
        id_handler(issue_destruction_cert, "cert_id"),
    )
    add_domain_command(
        subparsers,
        "ewaste-report",
        "e-waste dismantling and recovery report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _ewaste_report,
    )
