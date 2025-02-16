"""Plastics CLI commands: bales, wash, flake, pellets, shipments.

Entity groups cover record CRUD for the eight plastics
entities; the commands here run the gated operations on top.
Write commands need the ``plastics.write`` permission; the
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
from sortmark.plastics import receive_plastic_bale, record_contamination_sample
from sortmark.plastics_ops import (
    dispatch_plastic_shipment,
    plan_plastic_shipment,
    produce_flake_batch,
    produce_pellet_lot,
    record_extrusion_run,
    record_wash_run,
    void_wash_run,
)
from sortmark.plastics_reports import plastics_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

PLASTICS_COMMAND_PERMISSIONS = {
    "receive-plastic-bale": "plastics.write",
    "record-contamination-sample": "plastics.write",
    "record-wash-run": "plastics.write",
    "void-wash-run": "plastics.write",
    "produce-flake-batch": "plastics.write",
    "record-extrusion-run": "plastics.write",
    "produce-pellet-lot": "plastics.write",
    "plan-plastic-shipment": "plastics.write",
    "dispatch-plastic-shipment": "plastics.write",
    "plastics-report": "report.view",
}


def _plastics_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return plastics_report(store, reg, facility_id=args.facility_id)


def add_plastics_commands(subparsers: SubParsers) -> None:
    """Register plastics domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-plastic-bale",
        "receive a plastic bale against an active resin type",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--resin-id", kind=int, required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, required=True),
            CommandArg("--party-id", kind=int),
        ),
        call_handler(
            receive_plastic_bale,
            "code",
            "facility_id",
            "resin_id",
            "received_on",
            "gross_kg",
            "contamination_bp",
            "party_id",
        ),
    )
    add_domain_command(
        subparsers,
        "record-contamination-sample",
        "sample a graded bale and verdict it against its resin",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int, required=True),
            CommandArg("--sampled-on", required=True, help_text="ISO date"),
            CommandArg("--sample-grams", kind=int, required=True),
            CommandArg("--contaminant-grams", kind=int, required=True),
        ),
        call_handler(
            record_contamination_sample,
            "code",
            "facility_id",
            "bale_id",
            "sampled_on",
            "sample_grams",
            "contaminant_grams",
        ),
    )
    add_domain_command(
        subparsers,
        "record-wash-run",
        "wash a graded bale recording loss and throughput",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--washed-kg", kind=int, required=True),
            CommandArg("--minutes", kind=int, required=True),
        ),
        call_handler(
            record_wash_run,
            "code",
            "facility_id",
            "bale_id",
            "run_on",
            "input_kg",
            "washed_kg",
            "minutes",
        ),
    )
    add_domain_command(
        subparsers,
        "void-wash-run",
        "void a wash run and reopen its bale",
        (CommandArg("--run-id", kind=int, required=True),),
        id_handler(void_wash_run, "run_id"),
    )
    add_domain_command(
        subparsers,
        "produce-flake-batch",
        "flake a washed bale into a stored batch",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--bale-id", kind=int, required=True),
            CommandArg("--produced-on", required=True, help_text="ISO date"),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--flake-kg", kind=int, required=True),
            CommandArg("--fines-kg", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, required=True),
        ),
        call_handler(
            produce_flake_batch,
            "code",
            "facility_id",
            "bale_id",
            "produced_on",
            "input_kg",
            "flake_kg",
            "fines_kg",
            "moisture_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "record-extrusion-run",
        "extrude a stored flake batch into pellets",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--flake-batch-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--pellet-kg", kind=int, required=True),
            CommandArg("--minutes", kind=int, required=True),
        ),
        call_handler(
            record_extrusion_run,
            "code",
            "facility_id",
            "flake_batch_id",
            "run_on",
            "input_kg",
            "pellet_kg",
            "minutes",
        ),
    )
    add_domain_command(
        subparsers,
        "produce-pellet-lot",
        "produce a pellet lot priced by an active resin",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--resin-id", kind=int, required=True),
            CommandArg("--produced-on", required=True, help_text="ISO date"),
            CommandArg("--weight-kg", kind=int, required=True),
            CommandArg("--purity-bp", kind=int, required=True),
            CommandArg("--melt-flow-tenths", kind=int, required=True),
            CommandArg("--flake-batch-id", kind=int),
        ),
        call_handler(
            produce_pellet_lot,
            "code",
            "facility_id",
            "resin_id",
            "produced_on",
            "weight_kg",
            "purity_bp",
            "melt_flow_tenths",
            "flake_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "plan-plastic-shipment",
        "plan a shipment against a stored pellet lot",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--planned-on", required=True, help_text="ISO date"),
            CommandArg("--weight-kg", kind=int, required=True),
            CommandArg("--price-cents-per-kg", kind=int, required=True),
            CommandArg("--pellet-lot-id", kind=int),
            CommandArg("--party-id", kind=int),
        ),
        call_handler(
            plan_plastic_shipment,
            "code",
            "facility_id",
            "planned_on",
            "weight_kg",
            "price_cents_per_kg",
            "pellet_lot_id",
            "party_id",
        ),
    )
    add_domain_command(
        subparsers,
        "dispatch-plastic-shipment",
        "dispatch a shipment with its pellet lot",
        (CommandArg("--shipment-id", kind=int, required=True),),
        id_handler(dispatch_plastic_shipment, "shipment_id"),
    )
    add_domain_command(
        subparsers,
        "plastics-report",
        "plastics recycling report",
        (CommandArg("--facility-id", kind=int),),
        _plastics_report,
    )
