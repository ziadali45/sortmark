"""Fire prevention read models: risk register, due services, alarms.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact counts, kilograms and basis points in one
pass. Open thermal alarms age from their raised date; a camera
with repeated false alarms is visible beside its real ones.
"""

from __future__ import annotations

from sortmark.fire import (
    alarm_pass_bp,
    extinguisher_due,
    hydrant_adequate,
    pressure_ok,
    zone_risk_score,
    zone_stock_bp,
)
from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date


def zone_risk_register(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Every zone by live risk score, highest first."""
    rows: list[dict[str, object]] = []
    for zone in list_all_records(store, registry, "fire-zone"):
        maximum = row_int(zone, "max_stock_kg")
        current = row_int(zone, "current_stock_kg")
        rows.append(
            {
                "zone_id": row_int(zone, "id"),
                "code": str(zone["code"]),
                "label": str(zone["label"]),
                "facility_id": row_int(zone, "facility_id"),
                "risk_rating": str(zone["risk_rating"]),
                "status": str(zone["status"]),
                "max_stock_kg": maximum,
                "current_stock_kg": current,
                "headroom_kg": maximum - current,
                "stock_bp": zone_stock_bp(maximum, current) if maximum else 0,
                "risk_score": (
                    zone_risk_score(str(zone["risk_rating"]), maximum, current) if maximum else 0
                ),
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "risk_score"), str(row["code"])))
    return rows


def extinguisher_due_list(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """In-service and overdue extinguishers by next service date."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    units = rows_by_status(store, registry, "extinguisher", ("in_service", "overdue"))
    for unit in units:
        rows.append(
            {
                "extinguisher_id": row_int(unit, "id"),
                "code": str(unit["code"]),
                "kind": str(unit["kind"]),
                "location": str(unit["location"]),
                "status": str(unit["status"]),
                "next_service_on": str(unit["next_service_on"]),
                "days_to_service": days_between(
                    "on_date", on_date, "next_service_on", str(unit["next_service_on"])
                ),
                "standing": extinguisher_due(str(unit["next_service_on"]), on_date),
                "pressure_bp": row_int(unit, "pressure_bp"),
                "pressure_ok": pressure_ok(row_int(unit, "pressure_bp")),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "days_to_service"), str(row["code"])))
    return rows


def alarm_test_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Alarm device pass rates grouped by facility."""
    grouped: dict[int, dict[str, object]] = {}
    tests = rows_by_status(store, registry, "fire-alarm-test", ("recorded", "verified"))
    for test in tests:
        facility_id = row_int(test, "facility_id")
        entry = grouped.setdefault(
            facility_id,
            {"facility_id": facility_id, "tests": 0, "devices_tested": 0, "devices_failed": 0},
        )
        entry["tests"] = row_int(entry, "tests") + 1
        entry["devices_tested"] = row_int(entry, "devices_tested") + row_int(test, "devices_tested")
        entry["devices_failed"] = row_int(entry, "devices_failed") + row_int(test, "devices_failed")
    rows = list(grouped.values())
    for row in rows:
        row["pass_bp"] = alarm_pass_bp(
            row_int(row, "devices_tested"), row_int(row, "devices_failed")
        )
    rows.sort(key=lambda row: row_int(row, "facility_id"))
    return rows


def hydrant_adequacy(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Latest hydrant check per location with its adequacy verdict."""
    latest: dict[str, dict[str, object]] = {}
    checks = rows_by_status(store, registry, "hydrant-check", ("recorded", "verified"))
    for check in checks:
        location = str(check["location"])
        current = latest.get(location)
        if current is None or str(check["checked_on"]) >= str(current["checked_on"]):
            latest[location] = check
    rows: list[dict[str, object]] = []
    for location in sorted(latest):
        check = latest[location]
        flow = row_int(check, "flow_litres_per_minute")
        pressure = row_int(check, "pressure_bar_x10")
        rows.append(
            {
                "location": location,
                "facility_id": row_int(check, "facility_id"),
                "checked_on": str(check["checked_on"]),
                "flow_litres_per_minute": flow,
                "pressure_bar_x10": pressure,
                "adequate": hydrant_adequate(flow, pressure),
            }
        )
    return rows
