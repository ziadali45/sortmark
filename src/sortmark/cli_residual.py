"""Residual CLI commands: loads, credits, samples, targets.

Entity groups cover record CRUD for the eight residual entities;
the commands here run the gated operations on top. Write
commands need the ``residual.write`` permission; the combined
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
from sortmark.residual import (
    accept_disposal_load,
    cap_landfill_cell,
    close_diversion_target,
    dispatch_disposal_load,
    expire_diversion_credit,
    issue_diversion_credit,
    record_gas_flare_reading,
    record_leachate_sample,
    redeem_diversion_credit,
    reject_disposal_load,
    void_disposal_load,
)
from sortmark.residual_reports import residual_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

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


def _residual_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return residual_report(store, reg, on_date=args.on)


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
    add_domain_command(
        subparsers,
        "redeem-diversion-credit",
        "redeem an issued diversion credit",
        (
            CommandArg("--credit-id", kind=int, required=True),
            CommandArg("--redeemed-on", required=True, help_text="ISO date"),
        ),
        id_handler(redeem_diversion_credit, "credit_id", "redeemed_on"),
    )
    add_domain_command(
        subparsers,
        "expire-diversion-credit",
        "expire a diversion credit past its date",
        (
            CommandArg("--credit-id", kind=int, required=True),
            CommandArg("--on-date", required=True, help_text="ISO date"),
        ),
        id_handler(expire_diversion_credit, "credit_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "record-leachate-sample",
        "record a leachate sample for a cell",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--cell-id", kind=int, required=True),
            CommandArg("--sampled-on", required=True, help_text="ISO date"),
            CommandArg("--sampler", required=True),
            CommandArg("--ph-x10", kind=int, required=True),
            CommandArg("--ammonia-mg-l-x10", kind=int, required=True),
            CommandArg("--cod-mg-l", kind=int, required=True),
        ),
        call_handler(
            record_leachate_sample,
            "code",
            "facility_id",
            "cell_id",
            "sampled_on",
            "sampler",
            "ph_x10",
            "ammonia_mg_l_x10",
            "cod_mg_l",
        ),
    )
    add_domain_command(
        subparsers,
        "record-gas-flare-reading",
        "record a landfill gas flare reading",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--cell-id", kind=int, required=True),
            CommandArg("--read-on", required=True, help_text="ISO date"),
            CommandArg("--operator", required=True),
            CommandArg("--methane-bp", kind=int, required=True),
            CommandArg("--flow-m3-per-hour", kind=int, required=True),
            CommandArg("--flare-temp-c", kind=int, required=True),
            CommandArg("--uptime-minutes", kind=int, required=True),
        ),
        call_handler(
            record_gas_flare_reading,
            "code",
            "facility_id",
            "cell_id",
            "read_on",
            "operator",
            "methane_bp",
            "flow_m3_per_hour",
            "flare_temp_c",
            "uptime_minutes",
        ),
    )
    add_domain_command(
        subparsers,
        "close-diversion-target",
        "close a diversion target on its actuals",
        (
            CommandArg("--target-id", kind=int, required=True),
            CommandArg("--inbound-kg", kind=int, required=True),
            CommandArg("--diverted-kg", kind=int, required=True),
        ),
        id_handler(close_diversion_target, "target_id", "inbound_kg", "diverted_kg"),
    )
    add_domain_command(
        subparsers,
        "cap-landfill-cell",
        "cap a landfill cell and report its fill",
        (CommandArg("--cell-id", kind=int, required=True),),
        id_handler(cap_landfill_cell, "cell_id"),
    )
    add_domain_command(
        subparsers,
        "residual-report",
        "residual disposal and diversion report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _residual_report,
    )
