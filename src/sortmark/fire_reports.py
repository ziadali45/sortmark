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
    hot_load_band,
    hydrant_adequate,
    pressure_ok,
    thermal_severity,
    watch_coverage_bp,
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


def open_thermal_alarms(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Raised and acknowledged alarms with age and severity."""
    require_date("on_date", on_date)
    cameras = {
        row_int(camera, "id"): camera
        for camera in list_all_records(store, registry, "thermal-camera")
    }
    rows: list[dict[str, object]] = []
    alarms = rows_by_status(store, registry, "thermal-alarm", ("raised", "acknowledged"))
    for alarm in alarms:
        camera = cameras.get(row_int(alarm, "camera_id"))
        threshold = row_int(camera, "threshold_celsius_x10") if camera else 0
        peak = row_int(alarm, "peak_celsius_x10")
        rows.append(
            {
                "alarm_id": row_int(alarm, "id"),
                "code": str(alarm["code"]),
                "camera_id": row_int(alarm, "camera_id"),
                "camera_code": str(camera["code"]) if camera else "",
                "raised_on": str(alarm["raised_on"]),
                "age_days": days_between("raised_on", str(alarm["raised_on"]), "on_date", on_date),
                "peak_celsius_x10": peak,
                "severity": thermal_severity(peak, threshold),
                "status": str(alarm["status"]),
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "age_days"), str(row["code"])))
    return rows


def hot_load_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Hot load events grouped by handling band and action."""
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    for event in list_all_records(store, registry, "hot-load-event"):
        band = hot_load_band(row_int(event, "temperature_celsius_x10"))
        key = (band, str(event["action"]))
        entry = grouped.setdefault(
            key, {"band": band, "action": key[1], "events": 0, "quantity_kg": 0, "open": 0}
        )
        entry["events"] = row_int(entry, "events") + 1
        entry["quantity_kg"] = row_int(entry, "quantity_kg") + row_int(event, "quantity_kg")
        if str(event["status"]) == "detected":
            entry["open"] = row_int(entry, "open") + 1
    rows = list(grouped.values())
    rows.sort(key=lambda row: (str(row["band"]), str(row["action"])))
    return rows


def fire_watch_compliance(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Watch completion and check coverage grouped by zone."""
    grouped: dict[int, dict[str, object]] = {}
    for watch in list_all_records(store, registry, "fire-watch"):
        zone_id = row_int(watch, "zone_id")
        entry = grouped.setdefault(
            zone_id,
            {
                "zone_id": zone_id,
                "watches": 0,
                "completed": 0,
                "missed": 0,
                "checks_required": 0,
                "checks_completed": 0,
            },
        )
        entry["watches"] = row_int(entry, "watches") + 1
        if str(watch["status"]) == "completed":
            entry["completed"] = row_int(entry, "completed") + 1
        if str(watch["status"]) == "missed":
            entry["missed"] = row_int(entry, "missed") + 1
        entry["checks_required"] = row_int(entry, "checks_required") + row_int(
            watch, "checks_required"
        )
        entry["checks_completed"] = row_int(entry, "checks_completed") + row_int(
            watch, "checks_completed"
        )
    rows = list(grouped.values())
    for row in rows:
        row["coverage_bp"] = watch_coverage_bp(
            row_int(row, "checks_completed"), row_int(row, "checks_required")
        )
    rows.sort(key=lambda row: row_int(row, "zone_id"))
    return rows


def fire_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined fire prevention report for one date."""
    require_date("on_date", on_date)
    zones = zone_risk_register(store, registry)
    due = extinguisher_due_list(store, registry, on_date=on_date)
    open_alarms = open_thermal_alarms(store, registry, on_date=on_date)
    return {
        "on_date": on_date,
        "zones": zones,
        "restricted_zones": sum(1 for zone in zones if zone["status"] == "restricted"),
        "extinguishers": due,
        "overdue_extinguishers": sum(1 for unit in due if unit["standing"] == "overdue"),
        "alarm_tests": alarm_test_summary(store, registry),
        "hydrants": hydrant_adequacy(store, registry),
        "open_thermal_alarms": open_alarms,
        "hot_loads": hot_load_summary(store, registry),
        "fire_watches": fire_watch_compliance(store, registry),
    }
