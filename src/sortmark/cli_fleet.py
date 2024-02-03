"""Fleet CLI commands: fuel, odometers, inspections, services.

Entity groups cover record CRUD for the eight fleet entities;
the commands here run the gated operations on top. Write commands
need the ``fleet.write`` permission; the combined report is a
read.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import SubParsers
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


def _add_fuel_ops(subparsers: SubParsers) -> None:
    receive = subparsers.add_parser("receive-fuel-delivery", help="receive a fuel delivery")
    receive.add_argument("--delivery-id", type=int, required=True)
    receive.set_defaults(
        handler=lambda store, reg, args: receive_fuel_delivery(
            store, reg, args.delivery_id, actor=args.actor
        )
    )
    issue = subparsers.add_parser("issue-fuel", help="issue fuel to a vehicle")
    issue.add_argument("--tank-id", type=int, required=True)
    issue.add_argument("--code", required=True)
    issue.add_argument("--vehicle-id", type=int, required=True)
    issue.add_argument("--issued-on", required=True, help="ISO date")
    issue.add_argument("--litres", type=int, required=True)
    issue.add_argument("--odometer-km", type=int, required=True)
    issue.add_argument("--driver-name", required=True)
    issue.set_defaults(
        handler=lambda store, reg, args: issue_fuel(
            store,
            reg,
            args.tank_id,
            code=args.code,
            vehicle_id=args.vehicle_id,
            issued_on=args.issued_on,
            litres=args.litres,
            odometer_km=args.odometer_km,
            driver_name=args.driver_name,
            actor=args.actor,
        )
    )


def _add_service_op(subparsers: SubParsers) -> None:
    service = subparsers.add_parser("complete-fleet-service", help="complete a fleet service")
    service.add_argument("--service-id", type=int, required=True)
    service.add_argument("--completed-on", required=True, help="ISO date")
    service.add_argument("--odometer-km", type=int, required=True)
    service.add_argument("--cost-cents", type=int, default=0)
    service.add_argument("--interval-days", type=int, default=180)
    service.add_argument("--interval-km", type=int, default=20000)
    service.add_argument("--next-code", default="")
    service.set_defaults(handler=lambda store, reg, args: _serviced(store, reg, args))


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


def _add_vehicle_ops(subparsers: SubParsers) -> None:
    odometer = subparsers.add_parser("record-odometer", help="record an odometer reading")
    odometer.add_argument("--vehicle-id", type=int, required=True)
    odometer.add_argument("--code", required=True)
    odometer.add_argument("--read-on", required=True, help="ISO date")
    odometer.add_argument("--odometer-km", type=int, required=True)
    odometer.add_argument("--source", default="manual")
    odometer.set_defaults(
        handler=lambda store, reg, args: record_odometer(
            store,
            reg,
            args.vehicle_id,
            code=args.code,
            read_on=args.read_on,
            odometer_km=args.odometer_km,
            source=args.source,
            actor=args.actor,
        )
    )
    inspection = subparsers.add_parser(
        "complete-vehicle-inspection", help="complete a vehicle inspection"
    )
    inspection.add_argument("--inspection-id", type=int, required=True)
    inspection.add_argument("--checks-passed", type=int, required=True)
    inspection.add_argument("--defects", type=int, default=0)
    inspection.set_defaults(
        handler=lambda store, reg, args: complete_vehicle_inspection(
            store,
            reg,
            args.inspection_id,
            checks_passed=args.checks_passed,
            defects=args.defects,
            actor=args.actor,
        )
    )
    sweep = subparsers.add_parser("sweep-driver-checks", help="expire licence checks by date")
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: sweep_driver_checks(
            store, reg, on_date=args.on, actor=args.actor
        )
    )


def _add_report(subparsers: SubParsers) -> None:
    report = subparsers.add_parser("fleet-report", help="fleet and fuel report")
    report.add_argument("--on", required=True, help="ISO date for due and expiry rows")
    report.add_argument("--odometer-km", type=int, default=0)
    report.set_defaults(
        handler=lambda store, reg, args: {
            "tank_levels": tank_levels(store, reg),
            "fuel_consumption": fuel_consumption(store, reg),
            "services_due": services_due(store, reg, on_date=args.on, odometer_km=args.odometer_km),
            "tyre_alerts": tyre_alerts(store, reg),
            "licence_expiry": licence_expiry(store, reg, on_date=args.on),
            "inspections": inspection_summary(store, reg),
            "delivery_summary": delivery_summary(store, reg),
        }
    )


def add_fleet_commands(subparsers: SubParsers) -> None:
    """Register fleet domain commands on the parser."""
    _add_fuel_ops(subparsers)
    _add_vehicle_ops(subparsers)
    _add_service_op(subparsers)
    _add_report(subparsers)
