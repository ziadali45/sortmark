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
from sortmark.fleet import ServiceDue, complete_fleet_service, issue_fuel, receive_fuel_delivery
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
