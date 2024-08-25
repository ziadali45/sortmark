"""Residual CLI commands: loads, credits, samples, targets.

Entity groups cover record CRUD for the eight residual entities;
the commands here run the gated operations on top. Write
commands need the ``residual.write`` permission; the combined
report is a read.
"""

from __future__ import annotations

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.residual import (
    accept_disposal_load,
    dispatch_disposal_load,
    issue_diversion_credit,
    reject_disposal_load,
    void_disposal_load,
)

RESIDUAL_COMMAND_PERMISSIONS = {
    "dispatch-disposal-load": "residual.write",
    "accept-disposal-load": "residual.write",
    "reject-disposal-load": "residual.write",
    "void-disposal-load": "residual.write",
    "issue-diversion-credit": "residual.write",
    "redeem-diversion-credit": "residual.write",
    "expire-diversion-credit": "residual.write",
    "record-leachate-sample": "residual.write",
    "record-gas-flare-reading": "residual.write",
    "close-diversion-target": "residual.write",
    "cap-landfill-cell": "residual.write",
    "residual-report": "report.view",
}


def add_residual_commands(subparsers: SubParsers) -> None:
    """Register residual domain commands on the parser."""
    add_domain_command(
        subparsers,
        "dispatch-disposal-load",
        "dispatch a priced residual load",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--stream-id", kind=int, required=True),
            CommandArg("--contractor-id", kind=int, required=True),
            CommandArg("--dispatched-on", required=True, help_text="ISO date"),
            CommandArg("--net-kg", kind=int, required=True),
            CommandArg("--contamination-bp", kind=int, default=0),
            CommandArg("--cell-id", kind=int),
        ),
        call_handler(
            dispatch_disposal_load,
            "code",
            "facility_id",
            "stream_id",
            "contractor_id",
            "dispatched_on",
            "net_kg",
            "contamination_bp",
            "cell_id",
        ),
    )
    add_domain_command(
        subparsers,
        "accept-disposal-load",
        "accept a dispatched load and fill its cell",
        (CommandArg("--load-id", kind=int, required=True),),
        id_handler(accept_disposal_load, "load_id"),
    )
    add_domain_command(
        subparsers,
        "reject-disposal-load",
        "reject a dispatched load at the gate",
        (CommandArg("--load-id", kind=int, required=True),),
        id_handler(reject_disposal_load, "load_id"),
    )
    add_domain_command(
        subparsers,
        "void-disposal-load",
        "void a load and return its cell weight",
        (CommandArg("--load-id", kind=int, required=True),),
        id_handler(void_disposal_load, "load_id"),
    )
    add_domain_command(
        subparsers,
        "issue-diversion-credit",
        "issue a priced diversion credit",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--scheme", required=True),
            CommandArg("--credited-on", required=True, help_text="ISO date"),
            CommandArg("--diverted-kg", kind=int, required=True),
            CommandArg("--rate-cents-per-tonne", kind=int, required=True),
            CommandArg("--bonus-bp", kind=int, default=0),
            CommandArg("--expires-on", default=""),
            CommandArg("--stream-id", kind=int),
        ),
        call_handler(
            issue_diversion_credit,
            "code",
            "facility_id",
            "scheme",
            "credited_on",
            "diverted_kg",
            "rate_cents_per_tonne",
            "bonus_bp",
            "expires_on",
            "stream_id",
        ),
    )
