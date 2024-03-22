"""Fire prevention CLI commands: tests, services, alarms, watches.

Entity groups cover record CRUD for the eight fire entities;
the commands here run the gated operations on top. Write
commands need the ``fire.write`` permission; the combined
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
from sortmark.fire import (
    clear_thermal_alarm,
    complete_fire_watch,
    contain_hot_load,
    raise_thermal_alarm,
    record_alarm_test,
    service_extinguisher,
    set_zone_stock,
    sweep_overdue_extinguishers,
)
from sortmark.fire_reports import fire_report
from sortmark.specs import SpecRegistry
from sortmark.store import Store

FIRE_COMMAND_PERMISSIONS = {
    "record-alarm-test": "fire.write",
    "service-extinguisher": "fire.write",
    "sweep-extinguishers": "fire.write",
    "raise-thermal-alarm": "fire.write",
    "clear-thermal-alarm": "fire.write",
    "contain-hot-load": "fire.write",
    "complete-fire-watch": "fire.write",
    "set-zone-stock": "fire.write",
    "fire-report": "report.view",
}


def _fire_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return fire_report(store, reg, on_date=args.on)


def add_fire_commands(subparsers: SubParsers) -> None:
    """Register fire prevention domain commands on the parser."""
    add_domain_command(
        subparsers,
        "record-alarm-test",
        "record a fire alarm test",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--tested-on", required=True, help_text="ISO date"),
            CommandArg("--tester", required=True),
            CommandArg("--devices-tested", kind=int, required=True),
            CommandArg("--devices-failed", kind=int, required=True),
            CommandArg("--zone-id", kind=int),
        ),
        call_handler(
            record_alarm_test,
            "code",
            "facility_id",
            "tested_on",
            "tester",
            "devices_tested",
            "devices_failed",
            "zone_id",
        ),
    )
    add_domain_command(
        subparsers,
        "service-extinguisher",
        "service an extinguisher",
        (
            CommandArg("--extinguisher-id", kind=int, required=True),
            CommandArg("--serviced-on", required=True, help_text="ISO date"),
            CommandArg("--pressure-bp", kind=int, required=True),
        ),
        id_handler(service_extinguisher, "extinguisher_id", "serviced_on", "pressure_bp"),
    )
    add_domain_command(
        subparsers,
        "sweep-extinguishers",
        "mark overdue extinguishers",
        (CommandArg("--on-date", required=True, help_text="ISO date"),),
        call_handler(sweep_overdue_extinguishers, "on_date"),
    )
    add_domain_command(
        subparsers,
        "raise-thermal-alarm",
        "raise a thermal camera alarm",
        (
            CommandArg("--camera-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--raised-on", required=True, help_text="ISO date"),
            CommandArg("--peak-celsius-x10", kind=int, required=True),
        ),
        id_handler(raise_thermal_alarm, "camera_id", "code", "raised_on", "peak_celsius_x10"),
    )
    add_domain_command(
        subparsers,
        "clear-thermal-alarm",
        "clear a thermal camera alarm",
        (
            CommandArg("--alarm-id", kind=int, required=True),
            CommandArg("--cleared-on", required=True, help_text="ISO date"),
            CommandArg("--acknowledged-by", default=""),
            CommandArg("--false-alarm", store_true=True),
        ),
        id_handler(clear_thermal_alarm, "alarm_id", "cleared_on", "acknowledged_by", "false_alarm"),
    )
    add_domain_command(
        subparsers,
        "contain-hot-load",
        "contain a detected hot load",
        (
            CommandArg("--event-id", kind=int, required=True),
            CommandArg("--action", required=True),
        ),
        id_handler(contain_hot_load, "event_id", "action"),
    )
    add_domain_command(
        subparsers,
        "complete-fire-watch",
        "complete a fire watch",
        (
            CommandArg("--watch-id", kind=int, required=True),
            CommandArg("--checks-completed", kind=int, required=True),
        ),
        id_handler(complete_fire_watch, "watch_id", "checks_completed"),
    )
    add_domain_command(
        subparsers,
        "set-zone-stock",
        "restate a fire zone stock figure",
        (
            CommandArg("--zone-id", kind=int, required=True),
            CommandArg("--current-stock-kg", kind=int, required=True),
        ),
        id_handler(set_zone_stock, "zone_id", "current_stock_kg"),
    )
    add_domain_command(
        subparsers,
        "fire-report",
        "fire prevention report",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _fire_report,
    )
