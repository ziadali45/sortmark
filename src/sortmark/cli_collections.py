"""Collections CLI commands: rounds, stops, containers, points.

Entity groups cover record CRUD for the eight collections
entities; the commands here run the gated operations on top.
Write commands need the ``collections.write`` permission; the
combined report is a read.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.collections import (
    collect_service_point,
    collect_stop,
    complete_container_delivery,
    complete_crew_shift,
    complete_round,
    miss_stop,
    reschedule_missed,
    start_round,
    weigh_round,
)
from sortmark.collections_reports import collections_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

COLLECTIONS_COMMAND_PERMISSIONS = {
    "start-round": "collections.write",
    "collect-stop": "collections.write",
    "miss-stop": "collections.write",
    "complete-round": "collections.write",
    "complete-container-delivery": "collections.write",
    "weigh-round": "collections.write",
    "reschedule-missed": "collections.write",
    "complete-crew-shift": "collections.write",
    "collect-service-point": "collections.write",
    "collections-report": "report.view",
}


def _collections_report(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return collections_report(store, reg, on_date=args.on)


def add_collections_commands(subparsers: SubParsers) -> None:
    """Register collections domain commands on the parser."""
    add_domain_command(
        subparsers,
        "start-round",
        "start a planned collection round",
        (CommandArg("--round-id", kind=int, required=True),),
        id_handler(start_round, "round_id"),
    )
    add_domain_command(
        subparsers,
        "collect-stop",
        "collect one collection stop",
        (
            CommandArg("--stop-id", kind=int, required=True),
            CommandArg("--collected-kg", kind=int, required=True),
        ),
        id_handler(collect_stop, "stop_id", "collected_kg"),
    )
    add_domain_command(
        subparsers,
        "miss-stop",
        "miss one collection stop",
        (
            CommandArg("--stop-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--reported-on", required=True, help_text="ISO date"),
            CommandArg("--reason", required=True),
        ),
        id_handler(miss_stop, "stop_id", "code", "reported_on", "reason"),
    )
    add_domain_command(
        subparsers,
        "complete-round",
        "complete a collection round",
        (CommandArg("--round-id", kind=int, required=True),),
        id_handler(complete_round, "round_id"),
    )
    add_domain_command(
        subparsers,
        "complete-container-delivery",
        "complete a container delivery",
        (CommandArg("--delivery-id", kind=int, required=True),),
        id_handler(complete_container_delivery, "delivery_id"),
    )
    add_domain_command(
        subparsers,
        "weigh-round",
        "weigh a collection round",
        (
            CommandArg("--round-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--weighed-on", required=True, help_text="ISO date"),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--tare-kg", kind=int, required=True),
        ),
        id_handler(weigh_round, "round_id", "code", "weighed_on", "gross_kg", "tare_kg"),
    )
    add_domain_command(
        subparsers,
        "reschedule-missed",
        "reschedule a missed collection",
        (
            CommandArg("--missed-id", kind=int, required=True),
            CommandArg("--rescheduled-on", required=True, help_text="ISO date"),
        ),
        id_handler(reschedule_missed, "missed_id", "rescheduled_on"),
    )
    add_domain_command(
        subparsers,
        "complete-crew-shift",
        "complete a crew shift",
        (
            CommandArg("--crew-id", kind=int, required=True),
            CommandArg("--minutes-worked", kind=int, required=True),
        ),
        id_handler(complete_crew_shift, "crew_id", "minutes_worked"),
    )
    add_domain_command(
        subparsers,
        "collect-service-point",
        "collect a service point",
        (
            CommandArg("--point-id", kind=int, required=True),
            CommandArg("--collected-on", required=True, help_text="ISO date"),
        ),
        id_handler(collect_service_point, "point_id", "collected_on"),
    )
    add_domain_command(
        subparsers,
        "collections-report",
        "collections report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _collections_report,
    )
