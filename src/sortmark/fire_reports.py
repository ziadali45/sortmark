"""Fire prevention read models: risk register, due services, alarms.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact counts, kilograms and basis points with SQL
``GROUP BY``/``SUM``/``COUNT`` over bound parameters; per-row
listings select only the columns they print. Open thermal alarms
age from their raised date; a camera with repeated false alarms
is visible beside its real ones.
"""

from sortmark.fire import (
    alarm_pass_bp,
    extinguisher_due,
    hydrant_adequate,
    pressure_ok,
    thermal_severity,
    watch_coverage_bp,
    zone_risk_score,
    zone_stock_bp,
)
from sortmark.records import row_int, rows_by_status
from sortmark.store import Record, Records, Registry, Store
from sortmark.validation import days_between, require_date


def zone_risk_register(store: Store, registry: Registry) -> Records:
    """Every zone by live risk score, highest first."""
    rows: Records = []
    zones = store.query(
        "SELECT id, code, label, facility_id, risk_rating, status, "
        "max_stock_kg, current_stock_kg FROM fire_zones"
    )
    for zone in zones:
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


def extinguisher_due_list(store: Store, registry: Registry, *, on_date: str) -> Records:
    """In-service and overdue extinguishers by next service date."""
    require_date("on_date", on_date)
    rows: Records = []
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


def alarm_test_summary(store: Store, registry: Registry) -> Records:
    """Alarm device pass rates grouped by facility, aggregated in SQL."""
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS tests, "
        "COALESCE(SUM(devices_tested), 0) AS devices_tested, "
        "COALESCE(SUM(devices_failed), 0) AS devices_failed "
        "FROM fire_alarm_tests WHERE status IN (?, ?) "
        "GROUP BY facility_id ORDER BY facility_id",
        ("recorded", "verified"),
    )
    for row in rows:
        row["pass_bp"] = alarm_pass_bp(
            row_int(row, "devices_tested"), row_int(row, "devices_failed")
        )
    return rows


def hydrant_adequacy(store: Store, registry: Registry) -> Records:
    """Latest hydrant check per location with its adequacy verdict.

    The latest-per-location pick runs in SQL: newest ``checked_on``
    wins, a verified check beats a recorded one on the same date,
    and the higher id breaks any remaining tie.
    """
    checks = store.query(
        "SELECT location, facility_id, checked_on, flow_litres_per_minute, "
        "pressure_bar_x10 FROM ("
        "SELECT location, facility_id, checked_on, flow_litres_per_minute, "
        "pressure_bar_x10, ROW_NUMBER() OVER ("
        "PARTITION BY location ORDER BY checked_on DESC, "
        "CASE WHEN status = ? THEN 0 ELSE 1 END, id DESC"
        ") AS latest_rank FROM hydrant_checks WHERE status IN (?, ?)"
        ") WHERE latest_rank = 1 ORDER BY location",
        ("verified", "recorded", "verified"),
    )
    rows: Records = []
    for check in checks:
        location = str(check["location"])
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


def open_thermal_alarms(store: Store, registry: Registry, *, on_date: str) -> Records:
    """Raised and acknowledged alarms with age and severity."""
    require_date("on_date", on_date)
    alarms = store.query(
        "SELECT a.id, a.code, a.camera_id, a.raised_on, a.peak_celsius_x10, "
        "a.status, c.code AS camera_code, "
        "COALESCE(c.threshold_celsius_x10, 0) AS threshold_celsius_x10 "
        "FROM thermal_alarms a "
        "LEFT JOIN thermal_cameras c ON c.id = a.camera_id "
        "WHERE a.status IN (?, ?)",
        ("raised", "acknowledged"),
    )
    rows: Records = []
    for alarm in alarms:
        threshold = row_int(alarm, "threshold_celsius_x10")
        peak = row_int(alarm, "peak_celsius_x10")
        rows.append(
            {
                "alarm_id": row_int(alarm, "id"),
                "code": str(alarm["code"]),
                "camera_id": row_int(alarm, "camera_id"),
                "camera_code": str(alarm["camera_code"] or ""),
                "raised_on": str(alarm["raised_on"]),
                "age_days": days_between("raised_on", str(alarm["raised_on"]), "on_date", on_date),
                "peak_celsius_x10": peak,
                "severity": thermal_severity(peak, threshold),
                "status": str(alarm["status"]),
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "age_days"), str(row["code"])))
    return rows


def hot_load_summary(store: Store, registry: Registry) -> Records:
    """Hot load events grouped by handling band and action, in SQL.

    The band thresholds mirror :func:`sortmark.fire.hot_load_band`:
    under 500 (50.0C) is warm, under 800 is hot, the rest burning.
    """
    return store.query(
        "SELECT band, action, COUNT(*) AS events, "
        "COALESCE(SUM(quantity_kg), 0) AS quantity_kg, "
        "COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) AS open "
        "FROM ("
        "SELECT action, quantity_kg, status, "
        "CASE WHEN temperature_celsius_x10 < ? THEN 'warm' "
        "WHEN temperature_celsius_x10 < ? THEN 'hot' "
        "ELSE 'burning' END AS band FROM hot_load_events"
        ") GROUP BY band, action ORDER BY band, action",
        ("detected", 500, 800),
    )


def fire_watch_compliance(store: Store, registry: Registry) -> Records:
    """Watch completion and check coverage grouped by zone, in SQL."""
    rows = store.query(
        "SELECT zone_id, COUNT(*) AS watches, "
        "COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) AS completed, "
        "COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) AS missed, "
        "COALESCE(SUM(checks_required), 0) AS checks_required, "
        "COALESCE(SUM(checks_completed), 0) AS checks_completed "
        "FROM fire_watches GROUP BY zone_id ORDER BY zone_id",
        ("completed", "missed"),
    )
    for row in rows:
        row["coverage_bp"] = watch_coverage_bp(
            row_int(row, "checks_completed"), row_int(row, "checks_required")
        )
    return rows


def fire_report(store: Store, registry: Registry, *, on_date: str) -> Record:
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
