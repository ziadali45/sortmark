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
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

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
