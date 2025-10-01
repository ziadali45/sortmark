"""Thermal alarm operations for fire prevention.

Split from :mod:`sortmark.fire`, which re-exports these
names. Temperatures are tenths of a degree Celsius
throughout; a thermal alarm only exists past its camera's
threshold.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.fire_rules import thermal_excess_x10, thermal_severity
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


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
