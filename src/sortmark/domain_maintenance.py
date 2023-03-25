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
    kg_field,
    minute_of_day_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

PRIORITIES = ("low", "normal", "high", "urgent", "critical")
OPEN_WORK_ORDER_STATUSES = ("open", "in_progress", "on_hold")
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

SPARE_PART_SPEC = EntitySpec(
    name="spare-part",
    table="spare_parts",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("name"),
        choice_field("category", SPARE_CATEGORIES, default="other"),
        choice_field("unit", SPARE_UNITS, default="each"),
        int_field("stock_qty", minimum=0, default=0),
        int_field("reorder_point", minimum=0, default=0),
        int_field("reorder_qty", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        optional_ref_field("supplier_id", "party"),
        optional_text_field("bin_location"),
        int_field("lead_time_days", minimum=0, default=0),
        status_field(("active", "quarantined", "obsolete"), "active"),
    ),
    status_field="status",
    transitions={
        "active": ("quarantined", "obsolete"),
        "quarantined": ("active", "obsolete"),
        "obsolete": (),
    },
)

WORK_ORDER_PART_SPEC = EntitySpec(
    name="work-order-part",
    table="work_order_parts",
    fields=(
        code_field(),
        ref_field("work_order_id", "work-order"),
        ref_field("spare_part_id", "spare-part"),
        int_field("qty", minimum=1),
        int_field("returned_qty", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        cents_field("line_cost_cents"),
        date_field("issued_on"),
        optional_text_field("returned_on"),
        status_field(
            ("reserved", "issued", "partially_returned", "returned"),
            "issued",
        ),
    ),
    status_field="status",
    transitions={
        "reserved": ("issued", "returned"),
        "issued": ("partially_returned", "returned"),
        "partially_returned": ("returned",),
        "returned": (),
    },
)

SPARE_MOVEMENT_SPEC = EntitySpec(
    name="spare-movement",
    table="spare_movements",
    fields=(
        code_field(),
        ref_field("spare_part_id", "spare-part"),
        optional_ref_field("work_order_id", "work-order"),
        choice_field("kind", MOVEMENT_KINDS),
        int_field("qty_delta"),
        int_field("balance_after", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        int_field("value_cents", default=0),
        optional_text_field("reference"),
        date_field("occurred_on"),
        status_field(("recorded", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("void",), "void": ()},
)

DOWNTIME_SPEC = EntitySpec(
    name="downtime-event",
    table="downtime_events",
    fields=(
        code_field(),
        ref_field("equipment_id", "equipment"),
        optional_ref_field("work_order_id", "work-order"),
        choice_field("kind", DOWNTIME_KINDS, default="unplanned"),
        choice_field("cause", DOWNTIME_CAUSES, default="other"),
        date_field("occurred_on"),
        minute_of_day_field("start_minute"),
        int_field("duration_minutes", minimum=0, default=0),
        int_field("planned_minutes", minimum=0, default=0),
        kg_field("lost_kg", default=0),
        status_field(("recorded", "verified", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("verified", "void"), "verified": ("void",), "void": ()},
)

MAINTENANCE_SPECS = (
    SCHEDULE_SPEC,
    WORK_ORDER_SPEC,
    SPARE_PART_SPEC,
    WORK_ORDER_PART_SPEC,
    SPARE_MOVEMENT_SPEC,
    DOWNTIME_SPEC,
)


def register_maintenance(registry: SpecRegistry) -> None:
    for spec in MAINTENANCE_SPECS:
        registry.register(spec)
