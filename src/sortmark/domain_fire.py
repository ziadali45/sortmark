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
    optional_ref_field,
    recorded_status_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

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
