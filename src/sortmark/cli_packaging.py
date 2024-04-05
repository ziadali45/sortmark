"""Packaging CLI commands: receipts, issues, counts, returns.

Entity groups cover record CRUD for the eight packaging
entities; the commands here run the gated operations on top.
Write commands need the ``packaging.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.packaging import (
    issue_packaging,
    move_pallets,
    receive_packaging_batch,
    reconcile_packaging_count,
    use_labels,
)
from sortmark.packaging_reports import packaging_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

PACKAGING_COMMAND_PERMISSIONS = {
    "receive-packaging-batch": "packaging.write",
    "issue-packaging": "packaging.write",
    "reconcile-packaging-count": "packaging.write",
    "use-labels": "packaging.write",
    "move-pallets": "packaging.write",
    "record-wrap-check": "packaging.write",
    "credit-supplier-return": "packaging.write",
    "packaging-report": "report.view",
}


def _packaging_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return packaging_report(store, reg, since=args.since, on_date=args.on)


def add_packaging_commands(subparsers: SubParsers) -> None:
    """Register packaging domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-packaging-batch",
        "receive a packaging batch",
        (
            CommandArg("--item-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--received-on", required=True, help_text="ISO date"),
            CommandArg("--quantity", kind=int, required=True),
            CommandArg("--unit-cost-cents", kind=int, required=True),
            CommandArg("--party-id", kind=int),
            CommandArg("--expires-on", default=""),
        ),
        id_handler(
            receive_packaging_batch,
            "item_id",
            "code",
            "received_on",
            "quantity",
            "unit_cost_cents",
            "party_id",
            "expires_on",
        ),
    )
    add_domain_command(
        subparsers,
        "issue-packaging",
        "issue packaging oldest batch first",
        (
            CommandArg("--item-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--used-on", required=True, help_text="ISO date"),
            CommandArg("--quantity", kind=int, required=True),
            CommandArg("--bales-produced", kind=int, default=0),
            CommandArg("--waste-quantity", kind=int, default=0),
            CommandArg("--material-id", kind=int),
        ),
        id_handler(
            issue_packaging,
            "item_id",
            "code",
            "used_on",
            "quantity",
            "bales_produced",
            "waste_quantity",
            "material_id",
        ),
    )
    add_domain_command(
        subparsers,
        "reconcile-packaging-count",
        "reconcile a packaging count",
        (CommandArg("--count-id", kind=int, required=True),),
        id_handler(reconcile_packaging_count, "count_id"),
    )
    add_domain_command(
        subparsers,
        "use-labels",
        "record labels used and voided",
        (
            CommandArg("--batch-id", kind=int, required=True),
            CommandArg("--labels-used", kind=int, required=True),
            CommandArg("--labels-void", kind=int, default=0),
        ),
        id_handler(use_labels, "batch_id", "labels_used", "labels_void"),
    )
    add_domain_command(
        subparsers,
        "move-pallets",
        "move pallets in, out, back or damaged",
        (
            CommandArg("--pool-id", kind=int, required=True),
            CommandArg("--direction", required=True),
            CommandArg("--quantity", kind=int, required=True),
        ),
        id_handler(move_pallets, "pool_id", "direction", "quantity"),
    )
