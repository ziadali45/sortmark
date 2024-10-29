"""Textile CLI commands: lots, sorting, reuse, rags, bales, targets.

Entity groups cover record CRUD for the eight textile
entities; the commands here run the gated operations on top.
Write commands need the ``textiles.write`` permission; the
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
from sortmark.textiles import receive_textile_lot, record_sorting_run, void_sorting_run
from sortmark.textiles_ops import grade_garment_batch
from sortmark.textiles_reports import textiles_report

TEXTILES_COMMAND_PERMISSIONS = {
    "receive-textile-lot": "textiles.write",
    "record-sorting-run": "textiles.write",
    "void-sorting-run": "textiles.write",
    "grade-garment-batch": "textiles.write",
    "plan-rag-cutting": "textiles.write",
    "complete-rag-cutting": "textiles.write",
    "press-fibre-bale": "textiles.write",
    "set-textile-target": "textiles.write",
    "close-textile-target": "textiles.write",
    "textiles-report": "report.view",
}


def _textiles_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return textiles_report(store, reg, facility_id=args.facility_id)


def add_textiles_commands(subparsers: SubParsers) -> None:
    """Register textile domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-textile-lot",
        "receive a textile lot against an active source",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--source-id", kind=int, required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, required=True),
            CommandArg("--cotton-bp", kind=int, required=True),
            CommandArg("--polyester-bp", kind=int, required=True),
            CommandArg("--wool-bp", kind=int, required=True),
            CommandArg("--other-bp", kind=int, required=True),
        ),
        call_handler(
            receive_textile_lot,
            "code",
            "facility_id",
            "source_id",
            "received_on",
            "gross_kg",
            "contamination_bp",
            "cotton_bp",
            "polyester_bp",
            "wool_bp",
            "other_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "record-sorting-run",
        "sort a received lot into reuse rag and fibre",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--reuse-kg", kind=int, required=True),
            CommandArg("--rag-kg", kind=int, required=True),
            CommandArg("--fibre-kg", kind=int, required=True),
            CommandArg("--minutes", kind=int, required=True),
        ),
        call_handler(
            record_sorting_run,
            "code",
            "facility_id",
            "lot_id",
            "run_on",
            "input_kg",
            "reuse_kg",
            "rag_kg",
            "fibre_kg",
            "minutes",
        ),
    )
    add_domain_command(
        subparsers,
        "void-sorting-run",
        "void a sorting run and reopen its lot",
        (CommandArg("--run-id", kind=int, required=True),),
        id_handler(void_sorting_run, "run_id"),
    )
    add_domain_command(
        subparsers,
        "grade-garment-batch",
        "grade wearable garments by wear score",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--lot-id", kind=int, required=True),
            CommandArg("--graded-on", required=True, help_text="ISO date"),
            CommandArg("--wear-score-bp", kind=int, required=True),
            CommandArg("--item-count", kind=int, required=True),
            CommandArg("--weight-kg", kind=int, required=True),
        ),
        call_handler(
            grade_garment_batch,
            "code",
            "facility_id",
            "lot_id",
            "graded_on",
            "wear_score_bp",
            "item_count",
            "weight_kg",
        ),
    )
