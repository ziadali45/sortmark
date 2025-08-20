"""Fire prevention operations: services, alarms, hot loads, watches.

Checks and writes share one transaction so a zone cannot be
restricted, an extinguisher serviced or an alarm cleared on the
strength of a stale read. Temperatures are tenths of a degree
Celsius throughout; a thermal alarm only exists past its
camera's threshold, and a fire watch only completes when every
required check was walked. Reports live in
:mod:`sortmark.fire_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.fire_rules import HYDRANT_MIN_FLOW_LPM as HYDRANT_MIN_FLOW_LPM
from sortmark.fire_rules import HYDRANT_MIN_PRESSURE_BAR_X10 as HYDRANT_MIN_PRESSURE_BAR_X10
from sortmark.fire_rules import MIN_PRESSURE_BP as MIN_PRESSURE_BP
from sortmark.fire_rules import RATING_WEIGHTS as RATING_WEIGHTS
from sortmark.fire_rules import SERVICE_INTERVAL_DAYS as SERVICE_INTERVAL_DAYS
from sortmark.fire_rules import alarm_pass_bp as alarm_pass_bp
from sortmark.fire_rules import extinguisher_due as extinguisher_due
from sortmark.fire_rules import hot_load_band as hot_load_band
from sortmark.fire_rules import hydrant_adequate as hydrant_adequate
from sortmark.fire_rules import next_service_date as next_service_date
from sortmark.fire_rules import pressure_ok as pressure_ok
from sortmark.fire_rules import thermal_excess_x10 as thermal_excess_x10
from sortmark.fire_rules import thermal_severity as thermal_severity
from sortmark.fire_rules import zone_risk_score as zone_risk_score
from sortmark.fire_rules import zone_stock_bp as zone_stock_bp
from sortmark.money import ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def watch_checks_required(duration_minutes: int, interval_minutes: int = 60) -> int:
    """Checks a fire watch owes: one per interval, rounded up."""
    require_positive("duration_minutes", duration_minutes)
    require_positive("interval_minutes", interval_minutes)
    return -(-duration_minutes // interval_minutes)


def watch_coverage_bp(checks_completed: int, checks_required: int) -> int:
    """Share of required watch checks walked, capped at full."""
    require_non_negative("checks_completed", checks_completed)
    require_non_negative("checks_required", checks_required)
    if checks_required == 0:
        return 10000
    return min(10000, ratio_bp(checks_completed, checks_required))


def record_alarm_test(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    tested_on: str,
    tester: str,
    devices_tested: int,
    devices_failed: int,
    zone_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a fire alarm test, restricting its zone on any failure.

    A zone whose alarm devices failed cannot take more stock
    until a clean test lifts the restriction, so the test and
    the zone transition land in one transaction.
    """
    require_date("tested_on", tested_on)
    alarm_pass_bp(devices_tested, devices_failed)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "tested_on": tested_on,
            "tester": tester,
            "devices_tested": devices_tested,
            "devices_failed": devices_failed,
        }
        if zone_id is not None:
            zone = get_record(store, registry, "fire-zone", zone_id)
            if row_int(zone, "facility_id") != facility_id:
                raise ConflictError(f"zone {zone['code']} is at another facility")
            values["zone_id"] = zone_id
        test = create_record(store, registry, "fire-alarm-test", values, actor=actor)
        zone_status = ""
        if zone_id is not None:
            zone = get_record(store, registry, "fire-zone", zone_id)
            if devices_failed > 0 and str(zone["status"]) == "active":
                zone = transition_record(
                    store, registry, "fire-zone", zone_id, "restricted", actor=actor
                )
            elif devices_failed == 0 and str(zone["status"]) == "restricted":
                zone = transition_record(
                    store, registry, "fire-zone", zone_id, "active", actor=actor
                )
            zone_status = str(zone["status"])
    return {
        "test": test,
        "pass_bp": alarm_pass_bp(devices_tested, devices_failed),
        "zone_status": zone_status,
    }


def service_extinguisher(
    store: Store,
    registry: SpecRegistry,
    extinguisher_id: int,
    *,
    serviced_on: str,
    pressure_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Service an extinguisher and roll its next service date.

    A condemned or removed unit cannot return to service by
    being serviced; pressure below the minimum refuses the
    service rather than recording a unit nobody can rely on.
    """
    require_date("serviced_on", serviced_on)
    if not pressure_ok(pressure_bp):
        raise ValidationError(f"pressure_bp {pressure_bp} is below {MIN_PRESSURE_BP}")
    with store.transaction():
        unit = get_record(store, registry, "extinguisher", extinguisher_id)
        if str(unit["status"]) not in ("in_service", "overdue"):
            raise ConflictError(f"extinguisher {unit['code']} is {unit['status']}")
        if serviced_on < str(unit["serviced_on"]):
            raise ValidationError("serviced_on must not be before the last service")
        updated = update_record(
            store,
            registry,
            "extinguisher",
            extinguisher_id,
            {
                "serviced_on": serviced_on,
                "next_service_on": next_service_date(str(unit["kind"]), serviced_on),
                "pressure_bp": pressure_bp,
            },
            actor=actor,
        )
        if str(updated["status"]) == "overdue":
            updated = transition_record(
                store, registry, "extinguisher", extinguisher_id, "in_service", actor=actor
            )
    return updated


def sweep_overdue_extinguishers(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Move every in-service extinguisher past its date to overdue."""
    require_date("on_date", on_date)
    swept: list[str] = []
    with store.transaction():
        units = list_all_records(store, registry, "extinguisher", filters={"status": "in_service"})
        for unit in units:
            if str(unit["next_service_on"]) < on_date:
                transition_record(
                    store, registry, "extinguisher", row_int(unit, "id"), "overdue", actor=actor
                )
                swept.append(str(unit["code"]))
    return {"on_date": on_date, "swept": swept, "count": len(swept)}


def raise_thermal_alarm(
    store: Store,
    registry: SpecRegistry,
    camera_id: int,
    *,
    code: str,
    raised_on: str,
    peak_celsius_x10: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Raise a thermal alarm past an active camera's threshold."""
    require_date("raised_on", raised_on)
    require_non_negative("peak_celsius_x10", peak_celsius_x10)
    with store.transaction():
        camera = get_record(store, registry, "thermal-camera", camera_id)
        if str(camera["status"]) != "active":
            raise ConflictError(f"camera {camera['code']} is {camera['status']}")
        threshold = row_int(camera, "threshold_celsius_x10")
        if peak_celsius_x10 <= threshold:
            raise ValidationError(f"peak {peak_celsius_x10} does not exceed threshold {threshold}")
        alarm = create_record(
            store,
            registry,
            "thermal-alarm",
            {
                "code": code,
                "camera_id": camera_id,
                "raised_on": raised_on,
                "peak_celsius_x10": peak_celsius_x10,
            },
            actor=actor,
        )
    return {
        "alarm": alarm,
        "excess_celsius_x10": thermal_excess_x10(peak_celsius_x10, threshold),
        "severity": thermal_severity(peak_celsius_x10, threshold),
    }


def clear_thermal_alarm(
    store: Store,
    registry: SpecRegistry,
    alarm_id: int,
    *,
    cleared_on: str,
    acknowledged_by: str = "",
    false_alarm: bool = False,
    actor: str = "cli",
) -> dict[str, object]:
    """Acknowledge then clear a thermal alarm, or mark it false."""
    require_date("cleared_on", cleared_on)
    with store.transaction():
        alarm = get_record(store, registry, "thermal-alarm", alarm_id)
        if str(alarm["status"]) not in ("raised", "acknowledged"):
            raise ConflictError(f"thermal alarm {alarm['code']} is {alarm['status']}")
        if cleared_on < str(alarm["raised_on"]):
            raise ValidationError("cleared_on must not be before raised_on")
        values: dict[str, object] = {"cleared_on": cleared_on}
        if acknowledged_by:
            values["acknowledged_by"] = acknowledged_by
        update_record(store, registry, "thermal-alarm", alarm_id, values, actor=actor)
        target = "false_alarm" if false_alarm else "cleared"
        return transition_record(store, registry, "thermal-alarm", alarm_id, target, actor=actor)


def contain_hot_load(
    store: Store,
    registry: SpecRegistry,
    event_id: int,
    *,
    action: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Contain a detected hot load under its handling action.

    A burning load may not simply be cooled in place: at the
    burning band the only honest actions are rejection or
    quarantine, checked against the stored temperature.
    """
    if action not in ("cooled", "rejected", "quarantined"):
        raise ValidationError(f"unknown hot load action {action}")
    with store.transaction():
        event = get_record(store, registry, "hot-load-event", event_id)
        if str(event["status"]) != "detected":
            raise ConflictError(f"hot load {event['code']} is {event['status']}")
        band = hot_load_band(row_int(event, "temperature_celsius_x10"))
        if band == "burning" and action == "cooled":
            raise ConflictError(f"hot load {event['code']} is burning and cannot be cooled")
        update_record(store, registry, "hot-load-event", event_id, {"action": action}, actor=actor)
        contained = transition_record(
            store, registry, "hot-load-event", event_id, "contained", actor=actor
        )
    return {"event": contained, "band": band}


def complete_fire_watch(
    store: Store,
    registry: SpecRegistry,
    watch_id: int,
    *,
    checks_completed: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a fire watch only when every required check walked."""
    require_non_negative("checks_completed", checks_completed)
    with store.transaction():
        watch = get_record(store, registry, "fire-watch", watch_id)
        if str(watch["status"]) not in ("scheduled", "in_progress"):
            raise ConflictError(f"fire watch {watch['code']} is {watch['status']}")
        required = row_int(watch, "checks_required")
        if required == 0:
            required = watch_checks_required(row_int(watch, "duration_minutes"))
        if checks_completed < required:
            raise ConflictError(
                f"fire watch {watch['code']} walked {checks_completed} of {required} checks"
            )
        update_record(
            store,
            registry,
            "fire-watch",
            watch_id,
            {"checks_required": required, "checks_completed": checks_completed},
            actor=actor,
        )
        if str(watch["status"]) == "scheduled":
            transition_record(store, registry, "fire-watch", watch_id, "in_progress", actor=actor)
        return transition_record(store, registry, "fire-watch", watch_id, "completed", actor=actor)


def set_zone_stock(
    store: Store,
    registry: SpecRegistry,
    zone_id: int,
    *,
    current_stock_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Restate a zone's stock, refusing past its ceiling.

    A restricted zone takes no new stock: the figure may only
    fall until a clean alarm test lifts the restriction.
    """
    require_non_negative("current_stock_kg", current_stock_kg)
    with store.transaction():
        zone = get_record(store, registry, "fire-zone", zone_id)
        if str(zone["status"]) == "closed":
            raise ConflictError(f"fire zone {zone['code']} is closed")
        if current_stock_kg > row_int(zone, "max_stock_kg"):
            raise ConflictError(
                f"zone {zone['code']} ceiling {zone['max_stock_kg']} kg cannot hold "
                f"{current_stock_kg} kg"
            )
        if str(zone["status"]) == "restricted" and current_stock_kg > row_int(
            zone, "current_stock_kg"
        ):
            raise ConflictError(f"zone {zone['code']} is restricted and takes no new stock")
        updated = update_record(
            store,
            registry,
            "fire-zone",
            zone_id,
            {"current_stock_kg": current_stock_kg},
            actor=actor,
        )
    return {
        "zone": updated,
        "stock_bp": zone_stock_bp(row_int(updated, "max_stock_kg"), current_stock_kg),
        "risk_score": zone_risk_score(
            str(updated["risk_rating"]), row_int(updated, "max_stock_kg"), current_stock_kg
        ),
    }
