"""RDF CLI commands: gate, shred, bales, lots, targets, report.

Entity groups cover record CRUD for the eight RDF entities;
the commands here run the gated operations on top. Write
commands need the ``rdf.write`` permission; the combined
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
from sortmark.domain_rdf import AGGREGATE_GRADINGS, AGGREGATE_TYPES, BALE_GRADES
from sortmark.rdf_ops import (
    accept_rdf_feedstock,
    assess_rdf_target,
    book_aggregate_lot,
    book_rdf_bale,
    complete_rdf_batch,
    dispatch_rdf_shipment,
    issue_calorific_test,
    manifest_fines_lot,
)
from sortmark.rdf_reports import rdf_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

RDF_COMMAND_PERMISSIONS = {
    "accept-rdf-feedstock": "rdf.write",
    "complete-rdf-batch": "rdf.write",
    "book-rdf-bale": "rdf.write",
    "book-aggregate-lot": "rdf.write",
    "manifest-fines-lot": "rdf.write",
    "issue-calorific-test": "rdf.write",
    "dispatch-rdf-shipment": "rdf.write",
    "assess-rdf-target": "rdf.write",
    "rdf-report": "report.view",
}


def _rdf_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return rdf_report(store, reg, on_date=args.on)


def add_rdf_commands(subparsers: SubParsers) -> None:
    """Register RDF domain commands on the parser."""
    add_domain_command(
        subparsers,
        "accept-rdf-feedstock",
        "gate and value RDF feedstock on chlorine and moisture",
        (CommandArg("--feedstock-id", kind=int, required=True),),
        id_handler(accept_rdf_feedstock, "feedstock_id"),
    )
    add_domain_command(
        subparsers,
        "complete-rdf-batch",
        "complete an RDF batch with screened outputs",
        (
            CommandArg("--batch-id", kind=int, required=True),
            CommandArg("--rdf-grams", kind=int, required=True),
            CommandArg("--aggregate-grams", kind=int, default=0),
            CommandArg("--fines-grams", kind=int, default=0),
            CommandArg("--reject-grams", kind=int, default=0),
        ),
        id_handler(
            complete_rdf_batch,
            "batch_id",
            "rdf_grams",
            "aggregate_grams",
            "fines_grams",
            "reject_grams",
        ),
    )
    add_domain_command(
        subparsers,
        "book-rdf-bale",
        "book an RDF bale priced on heat purity and density",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--grade", required=True, choices=BALE_GRADES),
            CommandArg("--grams", kind=int, required=True),
            CommandArg("--volume-litres", kind=int, default=0),
            CommandArg("--calorific-kj-per-kg", kind=int, default=0),
            CommandArg("--moisture-bp", kind=int, default=0),
            CommandArg("--chlorine-bp", kind=int, default=0),
            CommandArg("--price-cents-per-kg", kind=int, default=0),
            CommandArg("--rdf-batch-id", kind=int),
        ),
        call_handler(
            book_rdf_bale,
            "code",
            "facility_id",
            "label",
            "grade",
            "grams",
            "volume_litres",
            "calorific_kj_per_kg",
            "moisture_bp",
            "chlorine_bp",
            "price_cents_per_kg",
            "rdf_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "book-aggregate-lot",
        "book an aggregate lot priced by type and grading",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--aggregate-type", required=True, choices=AGGREGATE_TYPES),
            CommandArg("--grading", required=True, choices=AGGREGATE_GRADINGS),
            CommandArg("--grams", kind=int, required=True),
            CommandArg("--fines-bp", kind=int, default=0),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--price-cents-per-kg", kind=int, default=0),
            CommandArg("--rdf-batch-id", kind=int),
        ),
        call_handler(
            book_aggregate_lot,
            "code",
            "facility_id",
            "label",
            "aggregate_type",
            "grading",
            "grams",
            "fines_bp",
            "contamination_bp",
            "price_cents_per_kg",
            "rdf_batch_id",
        ),
    )
    add_domain_command(
        subparsers,
        "manifest-fines-lot",
        "manifest a fines lot at its organic disposal rate",
        (CommandArg("--lot-id", kind=int, required=True),),
        id_handler(manifest_fines_lot, "lot_id"),
    )
    add_domain_command(
        subparsers,
        "issue-calorific-test",
        "issue a calorific test and reprice its bale",
        (CommandArg("--test-id", kind=int, required=True),),
        id_handler(issue_calorific_test, "test_id"),
    )
    add_domain_command(
        subparsers,
        "dispatch-rdf-shipment",
        "dispatch a planned RDF shipment at its net value",
        (
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--shipped-on", help_text="ISO date"),
        ),
        id_handler(dispatch_rdf_shipment, "shipment_id", "shipped_on"),
    )
    add_domain_command(
        subparsers,
        "assess-rdf-target",
        "assess an RDF target against grams produced",
        (
            CommandArg("--target-id", kind=int, required=True),
            CommandArg("--achieved-grams", kind=int, required=True),
        ),
        id_handler(assess_rdf_target, "target_id", "achieved_grams"),
    )
    add_domain_command(
        subparsers,
        "rdf-report",
        "RDF and aggregates production report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _rdf_report,
    )
