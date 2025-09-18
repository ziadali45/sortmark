"""Spare-part CLI commands for maintenance.

Split from :mod:`sortmark.cli_maintenance`, which registers
these alongside work orders, schedules, downtime and reports.
Every handler returns JSON-serialisable data and records
``--actor`` through the domain functions in
:mod:`sortmark.spares`.
"""

from __future__ import annotations

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.spares import adjust_spare_stock, issue_spare, receive_spare, return_spare


def add_spare_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "receive-spare",
        "receive spare stock, blended cost",
        (
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--unit-cost-cents", kind=int, required=True),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--reference", default=""),
        ),
        call_handler(
            receive_spare,
            "code",
            "spare_part_id",
            "qty",
            "unit_cost_cents",
            "occurred_on",
            "reference",
        ),
    )
    add_domain_command(
        subparsers,
        "issue-spare",
        "issue spares to a work order",
        (
            CommandArg("--code", required=True, help_text="part line code"),
            CommandArg("--work-order-id", kind=int, required=True),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
        ),
        call_handler(issue_spare, "code", "work_order_id", "spare_part_id", "qty", "issued_on"),
    )
    add_domain_command(
        subparsers,
        "return-spare",
        "return unused spares to stock",
        (
            CommandArg("--line-id", kind=int, required=True),
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--qty", kind=int, required=True),
            CommandArg("--returned-on", required=True, help_text="ISO date"),
        ),
        id_handler(return_spare, "line_id", "code", "qty", "returned_on"),
    )
    add_domain_command(
        subparsers,
        "adjust-spare",
        "stocktake correction or write-off",
        (
            CommandArg("--code", required=True, help_text="movement code"),
            CommandArg("--spare-part-id", kind=int, required=True),
            CommandArg("--qty-delta", kind=int, required=True),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--kind", default="adjustment"),
            CommandArg("--reference", default=""),
        ),
        call_handler(
            adjust_spare_stock,
            "code",
            "spare_part_id",
            "qty_delta",
            "occurred_on",
            "kind",
            "reference",
        ),
    )
