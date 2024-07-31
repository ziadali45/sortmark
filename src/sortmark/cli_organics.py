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
    form_windrow,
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
