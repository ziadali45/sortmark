"""Fleet CLI commands: fuel, odometers, inspections, services.

Entity groups cover record CRUD for the eight fleet entities;
the commands here run the gated operations on top. Write commands
need the ``fleet.write`` permission; the combined report is a
read.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.fleet import (
    ServiceDue,
    complete_fleet_service,
    complete_vehicle_inspection,
    issue_fuel,
    receive_fuel_delivery,
    record_odometer,
    sweep_driver_checks,
)
from sortmark.fleet_reports import (
    delivery_summary,
    fuel_consumption,
    inspection_summary,
    licence_expiry,
    services_due,
    tank_levels,
    tyre_alerts,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store

FLEET_COMMAND_PERMISSIONS = {
    "receive-fuel-delivery": "fleet.write",
    "issue-fuel": "fleet.write",
    "record-odometer": "fleet.write",
    "complete-vehicle-inspection": "fleet.write",
    "complete-fleet-service": "fleet.write",
    "sweep-driver-checks": "fleet.write",
    "fleet-report": "report.view",
}


def _serviced(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    result = complete_fleet_service(
        store,
        reg,
        args.service_id,
        completed_on=args.completed_on,
        odometer_km=args.odometer_km,
        cost_cents=args.cost_cents,
        interval_days=args.interval_days,
        interval_km=args.interval_km,
        next_code=args.next_code,
        actor=args.actor,
    )
    due = result["next_due"]
    return {
        "service": result["service"],
        "next_service": result["next_service"],
        "next_due": asdict(due) if isinstance(due, ServiceDue) else due,
    }


def _sweep_driver_checks(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return sweep_driver_checks(store, reg, on_date=args.on, actor=args.actor)


def _fleet_report(store: Store, reg: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return {
        "tank_levels": tank_levels(store, reg),
        "fuel_consumption": fuel_consumption(store, reg),
        "services_due": services_due(store, reg, on_date=args.on, odometer_km=args.odometer_km),
        "tyre_alerts": tyre_alerts(store, reg),
        "licence_expiry": licence_expiry(store, reg, on_date=args.on),
        "inspections": inspection_summary(store, reg),
        "delivery_summary": delivery_summary(store, reg),
    }


def add_fleet_commands(subparsers: SubParsers) -> None:
    """Register fleet domain commands on the parser."""
    add_domain_command(
        subparsers,
        "receive-fuel-delivery",
        "receive a fuel delivery",
        (CommandArg("--delivery-id", kind=int, required=True),),
        id_handler(receive_fuel_delivery, "delivery_id"),
    )
    add_domain_command(
        subparsers,
        "issue-fuel",
        "issue fuel to a vehicle",
        (
            CommandArg("--tank-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--vehicle-id", kind=int, required=True),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
            CommandArg("--litres", kind=int, required=True),
            CommandArg("--odometer-km", kind=int, required=True),
            CommandArg("--driver-name", required=True),
        ),
        id_handler(
            issue_fuel,
            "tank_id",
            "code",
            "vehicle_id",
            "issued_on",
            "litres",
            "odometer_km",
            "driver_name",
        ),
    )
    add_domain_command(
        subparsers,
        "record-odometer",
        "record an odometer reading",
        (
            CommandArg("--vehicle-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--read-on", required=True, help_text="ISO date"),
            CommandArg("--odometer-km", kind=int, required=True),
            CommandArg("--source", default="manual"),
        ),
        id_handler(record_odometer, "vehicle_id", "code", "read_on", "odometer_km", "source"),
    )
    add_domain_command(
        subparsers,
        "complete-vehicle-inspection",
        "complete a vehicle inspection",
        (
            CommandArg("--inspection-id", kind=int, required=True),
            CommandArg("--checks-passed", kind=int, required=True),
            CommandArg("--defects", kind=int, default=0),
        ),
        id_handler(complete_vehicle_inspection, "inspection_id", "checks_passed", "defects"),
    )
    add_domain_command(
        subparsers,
        "complete-fleet-service",
        "complete a fleet service",
        (
            CommandArg("--service-id", kind=int, required=True),
            CommandArg("--completed-on", required=True, help_text="ISO date"),
            CommandArg("--odometer-km", kind=int, required=True),
            CommandArg("--cost-cents", kind=int, default=0),
            CommandArg("--interval-days", kind=int, default=180),
            CommandArg("--interval-km", kind=int, default=20000),
            CommandArg("--next-code", default=""),
        ),
        _serviced,
    )
    add_domain_command(
        subparsers,
        "sweep-driver-checks",
        "expire licence checks by date",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _sweep_driver_checks,
    )
    add_domain_command(
        subparsers,
        "fleet-report",
        "fleet and fuel report",
        (
            CommandArg("--on", required=True, help_text="ISO date for due and expiry rows"),
            CommandArg("--odometer-km", kind=int, default=0),
        ),
        _fleet_report,
    )
