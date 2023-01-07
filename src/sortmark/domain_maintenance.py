"""Maintenance entity specs: schedules, work orders, spares, downtime.

Work orders moved here from the quality module when they grew
assignment, due dates and labour/parts costing; the table and its
original fields are unchanged, so existing records keep working.
Money is integer cents, durations integer minutes and stock integer
units throughout, matching the schema.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

PRIORITIES = ("low", "normal", "high", "urgent", "critical")
WORK_ORDER_KINDS = ("corrective", "preventive", "inspection", "breakdown", "overhaul")
SCHEDULE_KINDS = (
    "inspection",
    "lubrication",
    "calibration",
    "replacement",
    "cleaning",
    "overhaul",
)
SPARE_CATEGORIES = (
    "bearing",
    "belt",
    "motor",
    "sensor",
    "hydraulic",
    "electrical",
    "filter",
    "fastener",
    "other",
)
SPARE_UNITS = ("each", "set", "metre", "litre", "kg")
MOVEMENT_KINDS = ("receipt", "issue", "return", "adjustment", "write_off")
DOWNTIME_KINDS = ("planned", "unplanned", "breakdown", "changeover", "no_feed", "power_loss")
DOWNTIME_CAUSES = (
    "mechanical",
    "electrical",
    "blockage",
    "wear",
    "operator",
    "supply",
    "weather",
    "other",
)

SCHEDULE_SPEC = EntitySpec(
    name="maintenance-schedule",
    table="maintenance_schedules",
    fields=(
        code_field(),
        ref_field("equipment_id", "equipment"),
        text_field("title"),
        choice_field("kind", SCHEDULE_KINDS, default="inspection"),
        int_field("interval_days", minimum=1, default=90),
        int_field("lead_days", minimum=0, default=7),
        optional_text_field("last_done_on"),
        date_field("next_due_on"),
        int_field("estimated_minutes", minimum=0, default=0),
        optional_ref_field("assigned_user_id", "user"),
        status_field(("active", "paused", "retired"), "active"),
    ),
    status_field="status",
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
)

WORK_ORDER_SPEC = EntitySpec(
    name="work-order",
    table="work_orders",
    fields=(
        code_field(),
        ref_field("equipment_id", "equipment"),
        text_field("title"),
        choice_field("kind", WORK_ORDER_KINDS, default="corrective"),
        choice_field("priority", PRIORITIES, default="normal"),
        optional_ref_field("assigned_user_id", "user"),
        optional_ref_field("schedule_id", "maintenance-schedule"),
        date_field("opened_on"),
        optional_text_field("due_on"),
        optional_text_field("closed_on"),
        int_field("estimated_minutes", minimum=0, default=0),
        int_field("labour_minutes", minimum=0, default=0),
        cents_field("labour_rate_cents_per_hour"),
        cents_field("labour_cost_cents"),
        cents_field("parts_cost_cents"),
        cents_field("total_cost_cents"),
        int_field("downtime_minutes", minimum=0, default=0),
        status_field(("open", "in_progress", "on_hold", "done", "cancelled"), "open"),
    ),
    status_field="status",
    transitions={
        "open": ("in_progress", "on_hold", "cancelled"),
        "in_progress": ("on_hold", "done", "cancelled"),
        "on_hold": ("open", "in_progress", "cancelled"),
        "done": (),
        "cancelled": (),
    },
)

MAINTENANCE_SPECS = (SCHEDULE_SPEC, WORK_ORDER_SPEC)


def register_maintenance(registry: SpecRegistry) -> None:
    for spec in MAINTENANCE_SPECS:
        registry.register(spec)
