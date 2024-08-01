"""Organics CLI commands: feedstock, windrows, compost, biogas.

Entity groups cover record CRUD for the eight organics
entities; the commands here run the gated operations on top.
Write commands need the ``organics.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
)
from sortmark.organics import (
    accept_feedstock,
    activate_windrow,
    empty_digestate,
    fill_digestate,
    form_windrow,
    mature_windrow,
    record_quality_test,
    record_screening,
    record_turning,
    start_curing,
)
from sortmark.organics_reports import organics_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

ORGANICS_COMMAND_PERMISSIONS = {
    "accept-feedstock": "organics.write",
    "form-windrow": "organics.write",
    "activate-windrow": "organics.write",
    "record-turning": "organics.write",
    "start-curing": "organics.write",
    "record-compost-quality": "organics.write",
    "mature-windrow": "organics.write",
    "record-screening": "organics.write",
    "fill-digestate": "organics.write",
    "empty-digestate": "organics.write",
    "record-biogas": "organics.write",
    "book-compost-dispatch": "organics.write",
    "advance-compost-dispatch": "organics.write",
    "cancel-compost-dispatch": "organics.write",
    "organics-report": "report.view",
}


def _form_windrow(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return form_windrow(
        store,
        reg,
        code=args.code,
        facility_id=args.facility_id,
        label=args.label,
        formed_on=args.formed_on,
        batch_ids=tuple(args.batch_ids or ()),
        length_m=args.length_m,
        actor=args.actor,
    )


def _organics_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return organics_report(store, reg, on_date=args.on)


def add_organics_commands(subparsers: SubParsers) -> None:
    """Register organics domain commands on the parser."""
    add_domain_command(
        subparsers,
        "accept-feedstock",
        "gate a feedstock batch on contamination and moisture",
        (CommandArg("--batch-id", kind=int, required=True),),
        id_handler(accept_feedstock, "batch_id"),
    )
    add_domain_command(
        subparsers,
        "form-windrow",
        "form a windrow from accepted feedstock batches",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--formed-on", required=True, help_text="ISO date"),
            CommandArg("--batch-id", kind=int, append=True, dest="batch_ids", required=True),
            CommandArg("--length-m", kind=int, default=0),
        ),
        _form_windrow,
    )
    add_domain_command(
        subparsers,
        "activate-windrow",
        "move a forming windrow into its active phase",
        (CommandArg("--windrow-id", kind=int, required=True),),
        id_handler(activate_windrow, "windrow_id"),
    )
    add_domain_command(
        subparsers,
        "record-turning",
        "record a windrow turning and any watering",
        (
            CommandArg("--windrow-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--turned-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--temp-before-c-x10", kind=int, required=True),
            CommandArg("--temp-after-c-x10", kind=int, required=True),
            CommandArg("--moisture-bp", kind=int, required=True),
            CommandArg("--water-added-litres", kind=int, default=0),
        ),
        id_handler(
            record_turning,
            "windrow_id",
            "code",
            "turned_on",
            "operator",
            "temp_before_c_x10",
            "temp_after_c_x10",
            "moisture_bp",
            "water_added_litres",
        ),
    )
    add_domain_command(
        subparsers,
        "start-curing",
        "move an active windrow to curing at four weeks",
        (
            CommandArg("--windrow-id", kind=int, required=True),
            CommandArg("--on-date", required=True, help_text="ISO date"),
        ),
        id_handler(start_curing, "windrow_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "record-compost-quality",
        "record a compost quality test against a windrow",
        (
            CommandArg("--windrow-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--tested-on", required=True, help_text="ISO date"),
            CommandArg("--tester", required=True),
            CommandArg("--moisture-bp", kind=int, required=True),
            CommandArg("--organic-matter-bp", kind=int, required=True),
            CommandArg("--germination-bp", kind=int, required=True),
            CommandArg("--stability-index", kind=int, required=True),
            CommandArg(
                "--pathogen-result",
                default="pending",
                choices=("pass", "fail", "pending"),
            ),
        ),
        id_handler(
            record_quality_test,
            "windrow_id",
            "code",
            "tested_on",
            "tester",
            "moisture_bp",
            "organic_matter_bp",
            "germination_bp",
            "stability_index",
            "pathogen_result",
        ),
    )
    add_domain_command(
        subparsers,
        "mature-windrow",
        "mark a curing windrow mature at eight weeks",
        (
            CommandArg("--windrow-id", kind=int, required=True),
            CommandArg("--on-date", required=True, help_text="ISO date"),
        ),
        id_handler(mature_windrow, "windrow_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "record-screening",
        "screen a mature windrow into fine and oversize",
        (
            CommandArg("--windrow-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--screened-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--fine-kg", kind=int, required=True),
            CommandArg("--oversize-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, required=True),
            CommandArg("--screen-mm", kind=int, default=10),
        ),
        id_handler(
            record_screening,
            "windrow_id",
            "code",
            "screened_on",
            "operator",
            "input_kg",
            "fine_kg",
            "oversize_kg",
            "reject_kg",
            "screen_mm",
        ),
    )
    add_domain_command(
        subparsers,
        "fill-digestate",
        "add digestate to a tank",
        (
            CommandArg("--tank-id", kind=int, required=True),
            CommandArg("--litres", kind=int, required=True),
        ),
        id_handler(fill_digestate, "tank_id", "litres"),
    )
    add_domain_command(
        subparsers,
        "empty-digestate",
        "draw digestate down for land spreading",
        (
            CommandArg("--tank-id", kind=int, required=True),
            CommandArg("--emptied-on", required=True, help_text="ISO date"),
            CommandArg("--litres", kind=int),
        ),
        id_handler(empty_digestate, "tank_id", "emptied_on", "litres"),
    )
