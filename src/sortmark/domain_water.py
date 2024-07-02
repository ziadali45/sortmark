"""Water management entity specs: sources, tanks, dust, leaks.

A materials recovery plant drinks water three ways: dust
suppression on stockpiles and haul roads, washdown of bays and
vehicles, and process make-up. Sources carry a daily abstraction
limit, tanks buffer supply, readings track levels, quality tests
guard recycled water, and leaks are chased before they become a
standing loss. Volumes are integer litres throughout, pH and
turbidity tenths, so every figure is exact.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    optional_ref_field,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SOURCE_KINDS = ("mains", "borehole", "rainwater", "recycled")
SOURCE_STATUSES = ("active", "restricted", "offline", "retired")

WATER_SOURCE_SPEC = EntitySpec(
    name="water-source",
    table="water_sources",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", SOURCE_KINDS, default="mains"),
        int_field("daily_limit_litres", minimum=0, default=0),
        int_field("cost_cents_per_kilolitre", minimum=0, default=0),
        status_field(SOURCE_STATUSES, "active"),
    ),
    transitions={
        "active": ("restricted", "offline", "retired"),
        "restricted": ("active", "offline", "retired"),
        "offline": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

TANK_STATUSES = ("in_service", "cleaning", "repair", "retired")

WATER_TANK_SPEC = EntitySpec(
    name="water-tank",
    table="water_tanks",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("source_id", "water-source"),
        text_field("label"),
        int_field("capacity_litres", minimum=1, default=10000),
        int_field("current_litres", minimum=0, default=0),
        int_field("low_level_litres", minimum=0, default=1000),
        date_field("cleaned_on"),
        status_field(TANK_STATUSES, "in_service"),
    ),
    transitions={
        "in_service": ("cleaning", "repair", "retired"),
        "cleaning": ("in_service", "repair", "retired"),
        "repair": ("in_service", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

TANK_READING_SPEC = EntitySpec(
    name="tank-reading",
    table="tank_readings",
    fields=(
        code_field(),
        ref_field("tank_id", "water-tank"),
        date_field("read_on"),
        text_field("reader"),
        int_field("level_litres", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="read_on, id",
)

DUST_RUN_SPEC = EntitySpec(
    name="dust-suppression-run",
    table="dust_suppression_runs",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("tank_id", "water-tank"),
        text_field("area"),
        date_field("run_on"),
        text_field("operator"),
        int_field("duration_minutes", minimum=0, default=0),
        int_field("litres_used", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="run_on, id",
)

WASHDOWN_SPEC = EntitySpec(
    name="washdown-event",
    table="washdown_events",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("tank_id", "water-tank"),
        text_field("area"),
        date_field("washed_on"),
        text_field("operator"),
        int_field("litres_used", minimum=0, default=0),
        int_field("detergent_ml", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="washed_on, id",
)

WATER_QUALITY_SPEC = EntitySpec(
    name="water-quality-test",
    table="water_quality_tests",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("source_id", "water-source"),
        optional_ref_field("tank_id", "water-tank"),
        date_field("tested_on"),
        text_field("tester"),
        int_field("ph_x10", minimum=0, default=70),
        int_field("turbidity_ntu_x10", minimum=0, default=0),
        int_field("conductivity_us_cm", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="tested_on, id",
)

LEAK_STATUSES = ("reported", "investigating", "repaired", "closed")
LEAK_SEVERITIES = ("minor", "major", "burst")

LEAK_SPEC = EntitySpec(
    name="leak-report",
    table="leak_reports",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("tank_id", "water-tank"),
        text_field("location"),
        date_field("reported_on"),
        choice_field("severity", LEAK_SEVERITIES, default="minor"),
        int_field("loss_litres_per_day", minimum=0, default=0),
        optional_text_field("repaired_on"),
        status_field(LEAK_STATUSES, "reported"),
    ),
    transitions={
        "reported": ("investigating", "repaired", "closed"),
        "investigating": ("repaired", "closed"),
        "repaired": ("closed",),
        "closed": (),
    },
    order_by="reported_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

WATER_TARGET_SPEC = EntitySpec(
    name="water-target",
    table="water_targets",
    fields=(
        code_field(),
        facility_ref(),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=30),
        int_field("target_litres", minimum=0, default=0),
        int_field("actual_litres", minimum=0, default=0),
        status_field(TARGET_STATUSES, "active"),
    ),
    transitions={
        "active": ("met", "missed", "closed"),
        "met": ("closed",),
        "missed": ("closed",),
        "closed": (),
    },
    order_by="period_start, id",
)

WATER_SPECS = (
    WATER_SOURCE_SPEC,
    WATER_TANK_SPEC,
    TANK_READING_SPEC,
    DUST_RUN_SPEC,
    WASHDOWN_SPEC,
    WATER_QUALITY_SPEC,
    LEAK_SPEC,
    WATER_TARGET_SPEC,
)


def register_water(registry: SpecRegistry) -> None:
    for spec in WATER_SPECS:
        registry.register(spec)
