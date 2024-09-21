"""Carbon CLI commands: activity, inventories, offsets, targets.

Entity groups cover record CRUD for the eight carbon entities;
the commands here run the gated operations on top. Write
commands need the ``carbon.write`` permission; the combined
report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.carbon import (
    close_ghg_inventory,
    purchase_offset_credit,
    record_carbon_activity,
    retire_offsets,
    void_offset_retirement,
)
from sortmark.carbon_reports import carbon_report
from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store

CARBON_COMMAND_PERMISSIONS = {
    "record-carbon-activity": "carbon.write",
    "close-ghg-inventory": "carbon.write",
    "purchase-offset-credit": "carbon.write",
    "retire-offsets": "carbon.write",
    "void-offset-retirement": "carbon.write",
    "record-project-saving": "carbon.write",
    "issue-verification": "carbon.write",
    "set-carbon-target": "carbon.write",
    "close-carbon-target": "carbon.write",
    "carbon-report": "report.view",
}


def _carbon_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return carbon_report(store, reg, facility_id=args.facility_id)


def add_carbon_commands(subparsers: SubParsers) -> None:
    """Register carbon domain commands on the parser."""
    add_domain_command(
        subparsers,
        "record-carbon-activity",
        "record activity and compute its emissions",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--factor-id", kind=int, required=True),
            CommandArg("--activity-on", required=True, help_text="ISO date"),
            CommandArg("--quantity-milliunits", kind=int, required=True),
            CommandArg("--inventory-id", kind=int),
        ),
        call_handler(
            record_carbon_activity,
            "code",
            "facility_id",
            "factor_id",
            "activity_on",
            "quantity_milliunits",
            "inventory_id",
        ),
    )
    add_domain_command(
        subparsers,
        "close-ghg-inventory",
        "close an inventory on its scope totals",
        (CommandArg("--inventory-id", kind=int, required=True),),
        id_handler(close_ghg_inventory, "inventory_id"),
    )
    add_domain_command(
        subparsers,
        "purchase-offset-credit",
        "buy an offset credit at a per-tonne price",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--label", required=True),
            CommandArg("--registry-name", required=True),
            CommandArg("--vintage-year", kind=int, required=True),
            CommandArg("--quantity-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--purchased-on", required=True, help_text="ISO date"),
            CommandArg("--expires-on", default=""),
        ),
        call_handler(
            purchase_offset_credit,
            "code",
            "facility_id",
            "label",
            "registry_name",
            "vintage_year",
            "quantity_kg",
            "price_cents_per_tonne",
            "purchased_on",
            "expires_on",
        ),
    )
    add_domain_command(
        subparsers,
        "retire-offsets",
        "retire offset credit kilograms against an inventory",
        (
            CommandArg("--credit-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--retired-on", required=True, help_text="ISO date"),
            CommandArg("--quantity-kg", kind=int, required=True),
            CommandArg("--beneficiary", required=True),
            CommandArg("--reason", required=True),
            CommandArg("--inventory-id", kind=int),
        ),
        id_handler(
            retire_offsets,
            "credit_id",
            "code",
            "retired_on",
            "quantity_kg",
            "beneficiary",
            "reason",
            "inventory_id",
        ),
    )
    add_domain_command(
        subparsers,
        "void-offset-retirement",
        "void a retirement and restore the credit balance",
        (CommandArg("--retirement-id", kind=int, required=True),),
        id_handler(void_offset_retirement, "retirement_id"),
    )
