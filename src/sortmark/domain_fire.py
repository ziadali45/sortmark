"""Fire prevention entity specs: zones, extinguishers, alarms, watches.

Stored recyclables burn, so the yard is divided into fire zones
with a stock ceiling each, extinguishers and hydrants are serviced
and flow-checked on a cycle, thermal cameras watch stockpiles and
raise alarms past a threshold, hot loads are contained before they
join a pile, and a fire watch walks the zones out of hours.
Temperatures are tenths of a degree Celsius and pressures tenths
of a bar, so every reading is an exact integer.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    minute_of_day_field,
    optional_material_ref,
    optional_ref_field,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

ZONE_RATINGS = ("low", "medium", "high")
ZONE_STATUSES = ("active", "restricted", "closed")

FIRE_ZONE_SPEC = EntitySpec(
    name="fire-zone",
    table="fire_zones",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("risk_rating", ZONE_RATINGS, default="medium"),
        int_field("area_m2", minimum=1, default=100),
        kg_field("max_stock_kg"),
        kg_field("current_stock_kg", default=0),
        status_field(ZONE_STATUSES, "active"),
    ),
    transitions={
        "active": ("restricted", "closed"),
        "restricted": ("active", "closed"),
        "closed": ("active",),
    },
    order_by="label, id",
)

EXTINGUISHER_KINDS = ("water", "foam", "co2", "dry_powder")
EXTINGUISHER_STATUSES = ("in_service", "overdue", "condemned", "removed")

EXTINGUISHER_SPEC = EntitySpec(
    name="extinguisher",
    table="extinguishers",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("zone_id", "fire-zone"),
        choice_field("kind", EXTINGUISHER_KINDS, default="foam"),
        text_field("location"),
        int_field("size_kg", minimum=1, default=9),
        date_field("serviced_on"),
        date_field("next_service_on"),
        int_field("pressure_bp", minimum=0, default=10000),
        status_field(EXTINGUISHER_STATUSES, "in_service"),
    ),
    transitions={
        "in_service": ("overdue", "condemned", "removed"),
        "overdue": ("in_service", "condemned", "removed"),
        "condemned": ("removed",),
        "removed": (),
    },
    order_by="next_service_on, id",
)

FIRE_ALARM_TEST_SPEC = EntitySpec(
    name="fire-alarm-test",
    table="fire_alarm_tests",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("zone_id", "fire-zone"),
        date_field("tested_on"),
        text_field("tester"),
        int_field("devices_tested", minimum=0, default=0),
        int_field("devices_failed", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="tested_on, id",
)

HYDRANT_CHECK_SPEC = EntitySpec(
    name="hydrant-check",
    table="hydrant_checks",
    fields=(
        code_field(),
        facility_ref(),
        text_field("location"),
        date_field("checked_on"),
        text_field("checker"),
        int_field("flow_litres_per_minute", minimum=0, default=0),
        int_field("pressure_bar_x10", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="checked_on, id",
)

CAMERA_STATUSES = ("active", "fault", "offline", "retired")

THERMAL_CAMERA_SPEC = EntitySpec(
    name="thermal-camera",
    table="thermal_cameras",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("zone_id", "fire-zone"),
        text_field("label"),
        date_field("installed_on"),
        int_field("threshold_celsius_x10", minimum=0, default=700),
        status_field(CAMERA_STATUSES, "active"),
    ),
    transitions={
        "active": ("fault", "offline", "retired"),
        "fault": ("active", "offline", "retired"),
        "offline": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

THERMAL_ALARM_STATUSES = ("raised", "acknowledged", "cleared", "false_alarm")

THERMAL_ALARM_SPEC = EntitySpec(
    name="thermal-alarm",
    table="thermal_alarms",
    fields=(
        code_field(),
        ref_field("camera_id", "thermal-camera"),
        date_field("raised_on"),
        int_field("peak_celsius_x10", minimum=0, default=0),
        optional_text_field("acknowledged_by"),
        optional_text_field("cleared_on"),
        status_field(THERMAL_ALARM_STATUSES, "raised"),
    ),
    transitions={
        "raised": ("acknowledged", "cleared", "false_alarm"),
        "acknowledged": ("cleared", "false_alarm"),
        "cleared": (),
        "false_alarm": (),
    },
    order_by="raised_on, id",
)

HOT_LOAD_ACTIONS = ("cooled", "rejected", "quarantined")
HOT_LOAD_STATUSES = ("detected", "contained", "closed")

HOT_LOAD_EVENT_SPEC = EntitySpec(
    name="hot-load-event",
    table="hot_load_events",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("zone_id", "fire-zone"),
        optional_material_ref(),
        date_field("detected_on"),
        int_field("temperature_celsius_x10", minimum=0, default=0),
        choice_field("action", HOT_LOAD_ACTIONS, default="cooled"),
        kg_field("quantity_kg", default=0),
        status_field(HOT_LOAD_STATUSES, "detected"),
    ),
    transitions={
        "detected": ("contained", "closed"),
        "contained": ("closed",),
        "closed": (),
    },
    order_by="detected_on, id",
)

FIRE_WATCH_STATUSES = ("scheduled", "in_progress", "completed", "missed", "cancelled")

FIRE_WATCH_SPEC = EntitySpec(
    name="fire-watch",
    table="fire_watches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("zone_id", "fire-zone"),
        date_field("watch_on"),
        text_field("watcher"),
        minute_of_day_field("start_minute"),
        int_field("duration_minutes", minimum=1, default=480),
        int_field("checks_required", minimum=0, default=0),
        int_field("checks_completed", minimum=0, default=0),
        status_field(FIRE_WATCH_STATUSES, "scheduled"),
    ),
    transitions={
        "scheduled": ("in_progress", "missed", "cancelled"),
        "in_progress": ("completed", "missed"),
        "completed": (),
        "missed": (),
        "cancelled": (),
    },
    order_by="watch_on, start_minute, id",
)

FIRE_SPECS = (
    FIRE_ZONE_SPEC,
    EXTINGUISHER_SPEC,
    FIRE_ALARM_TEST_SPEC,
    HYDRANT_CHECK_SPEC,
    THERMAL_CAMERA_SPEC,
    THERMAL_ALARM_SPEC,
    HOT_LOAD_EVENT_SPEC,
    FIRE_WATCH_SPEC,
)


def register_fire(registry: SpecRegistry) -> None:
    for spec in FIRE_SPECS:
        registry.register(spec)
