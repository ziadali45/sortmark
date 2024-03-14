"""Warehouse CLI commands: movements, surveys, counts, holds, slots.

Entity groups cover record CRUD for the eight warehouse
entities; the commands here run the gated operations on top.
Write commands need the ``warehouse.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.warehouse import (
    book_loading_slot,
    move_stock,
    reconcile_count,
    release_quarantine_hold,
    survey_stockpile,
)
from sortmark.warehouse_insights import (
    bay_outlook,
    bay_valuations,
    quarantine_by_reason,
    slot_utilisation,
    stockpile_ageing,
    survey_drift,
    warehouse_alerts,
    yard_valuation,
)
from sortmark.warehouse_reports import movement_totals, warehouse_report

WAREHOUSE_COMMAND_PERMISSIONS = {
    "move-stock": "warehouse.write",
    "survey-stockpile": "warehouse.write",
    "reconcile-count": "warehouse.write",
    "release-quarantine-hold": "warehouse.write",
    "book-loading-slot": "warehouse.write",
    "warehouse-report": "report.view",
}


def _warehouse_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    since = args.since or args.on
    return {
        **warehouse_report(store, reg, as_of=args.on),
        "movements": movement_totals(store, reg, since=since, until=args.on),
        "valuation": yard_valuation(store, reg),
        "bay_valuations": [asdict(item) for item in bay_valuations(store, reg)],
        "stockpile_ageing": [asdict(item) for item in stockpile_ageing(store, reg, as_of=args.on)],
        "survey_drift": [asdict(item) for item in survey_drift(store, reg)],
        "quarantine_by_reason": [asdict(item) for item in quarantine_by_reason(store, reg)],
        "slot_utilisation": [asdict(item) for item in slot_utilisation(store, reg)],
        "bay_outlook": [
            asdict(item) for item in bay_outlook(store, reg, since=since, until=args.on)
        ],
        "alerts": [asdict(item) for item in warehouse_alerts(store, reg, as_of=args.on)],
    }


def add_warehouse_commands(subparsers: SubParsers) -> None:
    """Register warehouse domain commands on the parser."""
    add_domain_command(
        subparsers,
        "move-stock",
        "move stock between bays or in/out",
        (
            CommandArg("--code", required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--moved-on", required=True, help_text="ISO date"),
            CommandArg("--quantity-kg", kind=int, required=True),
            CommandArg("--moved-by", required=True),
            CommandArg("--from-bay-id", kind=int),
            CommandArg("--to-bay-id", kind=int),
        ),
        call_handler(
            move_stock,
            "code",
            "material_id",
            "moved_on",
            "quantity_kg",
            "moved_by",
            "from_bay_id",
            "to_bay_id",
        ),
    )
    add_domain_command(
        subparsers,
        "survey-stockpile",
        "survey a stockpile volume",
        (
            CommandArg("--stockpile-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--surveyed-on", required=True, help_text="ISO date"),
            CommandArg("--surveyor", required=True),
            CommandArg("--volume-m3-x10", kind=int, required=True),
            CommandArg("--density-kg-per-m3", kind=int, required=True),
        ),
        id_handler(
            survey_stockpile,
            "stockpile_id",
            "code",
            "surveyed_on",
            "surveyor",
            "volume_m3_x10",
            "density_kg_per_m3",
        ),
    )
    add_domain_command(
        subparsers,
        "reconcile-count",
        "reconcile an inventory count",
        (CommandArg("--count-id", kind=int, required=True),),
        id_handler(reconcile_count, "count_id"),
    )
    add_domain_command(
        subparsers,
        "release-quarantine-hold",
        "release or dispose a quarantine hold",
        (
            CommandArg("--hold-id", kind=int, required=True),
            CommandArg("--released-on", required=True, help_text="ISO date"),
            CommandArg("--dispose", store_true=True),
        ),
        id_handler(release_quarantine_hold, "hold_id", "released_on", "dispose"),
    )
    add_domain_command(
        subparsers,
        "book-loading-slot",
        "book kilograms on a loading slot",
        (
            CommandArg("--slot-id", kind=int, required=True),
            CommandArg("--quantity-kg", kind=int, required=True),
        ),
        id_handler(book_loading_slot, "slot_id", "quantity_kg"),
    )
    add_domain_command(
        subparsers,
        "warehouse-report",
        "warehouse and stock report",
        (
            CommandArg("--on", required=True, help_text="ISO date for ageing and slots"),
            CommandArg("--since", default="", help_text="ISO date, movement range start"),
        ),
        _warehouse_report,
    )
