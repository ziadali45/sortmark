"""Warehouse CLI commands: movements, surveys, counts, holds, slots.

Entity groups cover record CRUD for the eight warehouse
entities; the commands here run the gated operations on top.
Write commands need the ``warehouse.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
from sortmark.warehouse import (
    book_loading_slot,
    move_stock,
    reconcile_count,
    release_quarantine_hold,
    survey_stockpile,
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


def _add_stock_ops(subparsers: SubParsers) -> None:
    move = subparsers.add_parser("move-stock", help="move stock between bays or in/out")
    move.add_argument("--code", required=True)
    move.add_argument("--material-id", type=int, required=True)
    move.add_argument("--moved-on", required=True, help="ISO date")
    move.add_argument("--quantity-kg", type=int, required=True)
    move.add_argument("--moved-by", required=True)
    move.add_argument("--from-bay-id", type=int, default=None)
    move.add_argument("--to-bay-id", type=int, default=None)
    move.set_defaults(
        handler=lambda store, reg, args: move_stock(
            store,
            reg,
            code=args.code,
            material_id=args.material_id,
            moved_on=args.moved_on,
            quantity_kg=args.quantity_kg,
            moved_by=args.moved_by,
            from_bay_id=args.from_bay_id,
            to_bay_id=args.to_bay_id,
            actor=args.actor,
        )
    )
    survey = subparsers.add_parser("survey-stockpile", help="survey a stockpile volume")
    survey.add_argument("--stockpile-id", type=int, required=True)
    survey.add_argument("--code", required=True)
    survey.add_argument("--surveyed-on", required=True, help="ISO date")
    survey.add_argument("--surveyor", required=True)
    survey.add_argument("--volume-m3-x10", type=int, required=True)
    survey.add_argument("--density-kg-per-m3", type=int, required=True)
    survey.set_defaults(
        handler=lambda store, reg, args: survey_stockpile(
            store,
            reg,
            args.stockpile_id,
            code=args.code,
            surveyed_on=args.surveyed_on,
            surveyor=args.surveyor,
            volume_m3_x10=args.volume_m3_x10,
            density_kg_per_m3=args.density_kg_per_m3,
            actor=args.actor,
        )
    )


def _add_count_ops(subparsers: SubParsers) -> None:
    reconcile = subparsers.add_parser("reconcile-count", help="reconcile an inventory count")
    reconcile.add_argument("--count-id", type=int, required=True)
    reconcile.set_defaults(
        handler=lambda store, reg, args: reconcile_count(
            store, reg, args.count_id, actor=args.actor
        )
    )
    release = subparsers.add_parser(
        "release-quarantine-hold", help="release or dispose a quarantine hold"
    )
    release.add_argument("--hold-id", type=int, required=True)
    release.add_argument("--released-on", required=True, help="ISO date")
    release.add_argument("--dispose", action="store_true")
    release.set_defaults(
        handler=lambda store, reg, args: release_quarantine_hold(
            store,
            reg,
            args.hold_id,
            released_on=args.released_on,
            dispose=args.dispose,
            actor=args.actor,
        )
    )
    book = subparsers.add_parser("book-loading-slot", help="book kilograms on a loading slot")
    book.add_argument("--slot-id", type=int, required=True)
    book.add_argument("--quantity-kg", type=int, required=True)
    book.set_defaults(
        handler=lambda store, reg, args: book_loading_slot(
            store, reg, args.slot_id, quantity_kg=args.quantity_kg, actor=args.actor
        )
    )


def _add_report(subparsers: SubParsers) -> None:
    report = subparsers.add_parser("warehouse-report", help="warehouse and stock report")
    report.add_argument("--on", required=True, help="ISO date for ageing and slots")
    report.add_argument("--since", default="", help="ISO date, movement range start")
    report.set_defaults(
        handler=lambda store, reg, args: {
            **warehouse_report(store, reg, as_of=args.on),
            "movements": movement_totals(store, reg, since=args.since or args.on, until=args.on),
        }
    )


def add_warehouse_commands(subparsers: SubParsers) -> None:
    """Register warehouse domain commands on the parser."""
    _add_stock_ops(subparsers)
    _add_count_ops(subparsers)
    _add_report(subparsers)
