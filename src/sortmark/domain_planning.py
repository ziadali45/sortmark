"""Production planning entity specs.

A production plan is the plant's intent for one horizon at one
facility: which materials, on which sorting lines, how many
kilograms and minutes, in which order. It is deliberately not a
run, a shift roster or a maintenance order — those record what
happened; these specs state what was supposed to happen, so plan
versus actual variance can be measured honestly. Line-capacity
rows bound what a line can take in a period once planned downtime
is removed. Material forecasts predict inbound feedstock and are
scored after the fact; material-availability rows state how much
of a material can be committed to plans. Capacity reservations
hold line minutes for one plan line, planned downtime windows
reserve minutes for stopping on purpose, and variance reviews
close the loop when actuals drift beyond the plan's threshold.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    kg_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

PLAN_HORIZONS = ("daily", "weekly", "monthly", "rolling")

PLAN_STATUSES = ("draft", "frozen", "active", "completed", "cancelled")

PRODUCTION_PLAN_SPEC = EntitySpec(
    name="production-plan",
    table="production_plans",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("title"),
        choice_field("horizon", PLAN_HORIZONS, default="weekly"),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("freeze_days", minimum=0, default=2),
        bp_field("variance_threshold_bp", default=1000),
        kg_field("planned_kg", default=0),
        kg_field("actual_kg", default=0),
        optional_text_field("frozen_on"),
        status_field(PLAN_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("frozen", "cancelled"),
        "frozen": ("active", "cancelled"),
        "active": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="starts_on, id",
)

PLAN_LINE_STATUSES = ("planned", "scheduled", "in_progress", "completed", "cancelled")

PLAN_LINE_SPEC = EntitySpec(
    name="plan-line",
    table="plan_lines",
    fields=(
        code_field(),
        ref_field("plan_id", "production-plan"),
        ref_field("line_id", "line"),
        ref_field("material_id", "material"),
        kg_field("planned_kg", default=0),
        kg_field("actual_kg", default=0),
        int_field("planned_minutes", minimum=0, default=0),
        int_field("sequence_no", minimum=1, default=1),
        int_field("priority", minimum=1, default=3),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("variance_kg", default=0),
        int_field("variance_bp", default=0),
        status_field(PLAN_LINE_STATUSES, "planned"),
    ),
    status_field="status",
    transitions={
        "planned": ("scheduled", "cancelled"),
        "scheduled": ("in_progress", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="sequence_no, starts_on, id",
)

CAPACITY_STATUSES = ("draft", "confirmed", "superseded")

LINE_CAPACITY_SPEC = EntitySpec(
    name="line-capacity",
    table="line_capacities",
    fields=(
        code_field(),
        ref_field("line_id", "line"),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("available_minutes", minimum=0, default=0),
        int_field("downtime_minutes", minimum=0, default=0),
        kg_field("capacity_kg", default=0),
        kg_field("effective_capacity_kg", default=0),
        kg_field("planned_kg", default=0),
        int_field("utilisation_bp", minimum=0, default=0),
        status_field(CAPACITY_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("confirmed", "superseded"),
        "confirmed": ("superseded",),
        "superseded": (),
    },
    order_by="starts_on, id",
)

FORECAST_METHODS = ("rolling_average", "seasonal", "contracted", "manual")

FORECAST_STATUSES = ("draft", "published", "scored", "superseded")

MATERIAL_FORECAST_SPEC = EntitySpec(
    name="material-forecast",
    table="material_forecasts",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        date_field("starts_on"),
        date_field("ends_on"),
        choice_field("method", FORECAST_METHODS, default="rolling_average"),
        kg_field("forecast_kg", default=0),
        kg_field("actual_kg", default=0),
        bp_field("confidence_bp", default=7000),
        int_field("error_bp", minimum=0, default=0),
        int_field("bias_bp", default=0),
        status_field(FORECAST_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("published", "superseded"),
        "published": ("scored", "superseded"),
        "scored": (),
        "superseded": (),
    },
    order_by="starts_on, id",
)

AVAILABILITY_STATUSES = ("draft", "confirmed", "stale")

MATERIAL_AVAILABILITY_SPEC = EntitySpec(
    name="material-availability",
    table="material_availabilities",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        optional_ref_field("forecast_id", "material-forecast"),
        date_field("starts_on"),
        date_field("ends_on"),
        kg_field("available_kg", default=0),
        kg_field("committed_kg", default=0),
        kg_field("shortage_kg", default=0),
        int_field("coverage_bp", minimum=0, default=0),
        status_field(AVAILABILITY_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("confirmed", "stale"),
        "confirmed": ("stale",),
        "stale": (),
    },
    order_by="starts_on, id",
)

RESERVATION_STATUSES = ("held", "confirmed", "released", "expired")

CAPACITY_RESERVATION_SPEC = EntitySpec(
    name="capacity-reservation",
    table="capacity_reservations",
    fields=(
        code_field(),
        ref_field("plan_line_id", "plan-line"),
        ref_field("line_id", "line"),
        optional_ref_field("capacity_id", "line-capacity"),
        int_field("reserved_minutes", minimum=0, default=0),
        kg_field("reserved_kg", default=0),
        date_field("starts_on"),
        date_field("ends_on"),
        status_field(RESERVATION_STATUSES, "held"),
    ),
    status_field="status",
    transitions={
        "held": ("confirmed", "released", "expired"),
        "confirmed": ("released", "expired"),
        "released": (),
        "expired": (),
    },
    order_by="starts_on, id",
)

DOWNTIME_KINDS = (
    "planned_maintenance",
    "changeover",
    "deep_clean",
    "inspection",
    "holiday",
)

DOWNTIME_STATUSES = ("proposed", "approved", "completed", "cancelled")

DOWNTIME_WINDOW_PLAN_SPEC = EntitySpec(
    name="downtime-window-plan",
    table="downtime_window_plans",
    fields=(
        code_field(),
        ref_field("line_id", "line"),
        optional_ref_field("capacity_id", "line-capacity"),
        choice_field("kind", DOWNTIME_KINDS, default="planned_maintenance"),
        text_field("reason"),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("planned_minutes", minimum=0, default=0),
        kg_field("capacity_impact_kg", default=0),
        status_field(DOWNTIME_STATUSES, "proposed"),
    ),
    status_field="status",
    transitions={
        "proposed": ("approved", "cancelled"),
        "approved": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="starts_on, id",
)

VARIANCE_CAUSES = (
    "feedstock_shortage",
    "contamination",
    "equipment",
    "staffing",
    "demand_change",
    "other",
)

VARIANCE_REVIEW_STATUSES = ("open", "actioned", "closed")

PLAN_VARIANCE_REVIEW_SPEC = EntitySpec(
    name="plan-variance-review",
    table="plan_variance_reviews",
    fields=(
        code_field(),
        ref_field("plan_id", "production-plan"),
        optional_ref_field("plan_line_id", "plan-line"),
        date_field("reviewed_on"),
        kg_field("planned_kg", default=0),
        kg_field("actual_kg", default=0),
        int_field("variance_kg", default=0),
        int_field("variance_bp", default=0),
        choice_field("cause", VARIANCE_CAUSES, default="other"),
        optional_text_field("action"),
        status_field(VARIANCE_REVIEW_STATUSES, "open"),
    ),
    status_field="status",
    transitions={
        "open": ("actioned", "closed"),
        "actioned": ("closed",),
        "closed": (),
    },
    order_by="reviewed_on, id",
)

PLANNING_SPECS = (
    PRODUCTION_PLAN_SPEC,
    PLAN_LINE_SPEC,
    LINE_CAPACITY_SPEC,
    MATERIAL_FORECAST_SPEC,
    MATERIAL_AVAILABILITY_SPEC,
    CAPACITY_RESERVATION_SPEC,
    DOWNTIME_WINDOW_PLAN_SPEC,
    PLAN_VARIANCE_REVIEW_SPEC,
)


def register_planning(registry: SpecRegistry) -> None:
    for spec in PLANNING_SPECS:
        registry.register(spec)
