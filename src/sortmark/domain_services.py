"""Site services entity specs.

A service schedule is the recurring facilities obligation — cleaning,
pest control, an internal waste-collection round, a security patrol
rota or a periodic inspection — at one facility, performed by a
contractor party where one is engaged and by site staff where the
party link is NULL; no separate contractor entity duplicates the
party. Each generated occurrence is a service visit scored on tasks
done. Patrols record checkpoint coverage, the key register tracks
copies out on loan, uniform items carry the stock balance behind
each issue, and facility inspections score checks passed. Status
moves only through the declared transitions; the gated operations in
:mod:`sortmark.services` own scoring, credits and stock movement.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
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

SCHEDULE_KINDS = ("cleaning", "pest_control", "waste_round", "security", "inspection", "other")

SCHEDULE_STATUSES = ("active", "paused", "ended")

SERVICE_SCHEDULE_SPEC = EntitySpec(
    name="service-schedule",
    table="service_schedules",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("party_id", "party"),
        choice_field("kind", SCHEDULE_KINDS, default="cleaning"),
        text_field("area"),
        int_field("frequency_days", minimum=1, default=7),
        date_field("starts_on"),
        optional_text_field("ends_on"),
        date_field("next_due_on"),
        int_field("grace_days", minimum=0, default=0),
        int_field("tasks_per_visit", minimum=1, default=1),
        cents_field("visit_fee_cents"),
        bp_field("credit_rate_bp"),
        bp_field("credit_per_day_bp"),
        bp_field("late_penalty_bp_per_day"),
        status_field(SCHEDULE_STATUSES, "active"),
    ),
    status_field="status",
    transitions={
        "active": ("paused", "ended"),
        "paused": ("active", "ended"),
        "ended": (),
    },
    order_by="next_due_on, id",
)

VISIT_STATUSES = ("scheduled", "completed", "missed", "cancelled", "waived")

SERVICE_VISIT_SPEC = EntitySpec(
    name="service-visit",
    table="service_visits",
    fields=(
        code_field(),
        ref_field("schedule_id", "service-schedule"),
        date_field("due_on"),
        optional_text_field("visited_on"),
        int_field("tasks_total", minimum=0, default=0),
        int_field("tasks_done", minimum=0, default=0),
        kg_field("collected_kg", default=0),
        bp_field("score_bp"),
        cents_field("credit_cents"),
        status_field(VISIT_STATUSES, "scheduled"),
    ),
    status_field="status",
    transitions={
        "scheduled": ("completed", "missed", "cancelled"),
        "completed": (),
        "missed": ("waived",),
        "cancelled": (),
        "waived": (),
    },
    order_by="due_on, id",
)

PATROL_STATUSES = ("planned", "in_progress", "completed", "abandoned")

SECURITY_PATROL_SPEC = EntitySpec(
    name="security-patrol",
    table="security_patrols",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("party_id", "party"),
        text_field("route"),
        date_field("patrolled_on"),
        int_field("checkpoints_total", minimum=0, default=0),
        int_field("checkpoints_hit", minimum=0, default=0),
        bp_field("coverage_bp"),
        status_field(PATROL_STATUSES, "planned"),
    ),
    status_field="status",
    transitions={
        "planned": ("in_progress", "completed", "abandoned"),
        "in_progress": ("completed", "abandoned"),
        "completed": (),
        "abandoned": (),
    },
    order_by="patrolled_on, id",
)

SITE_KEY_SPEC = EntitySpec(
    name="site-key",
    table="site_keys",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("label"),
        int_field("copies_total", minimum=0, default=1),
        int_field("copies_out", minimum=0, default=0),
        status_field(("active", "retired"), "active"),
    ),
    status_field="status",
    transitions={"active": ("retired",), "retired": ("active",)},
    order_by="label, id",
)

KEY_LOAN_STATUSES = ("out", "returned", "lost")

KEY_LOAN_SPEC = EntitySpec(
    name="key-loan",
    table="key_loans",
    fields=(
        code_field(),
        ref_field("key_id", "site-key"),
        optional_ref_field("party_id", "party"),
        text_field("holder_name"),
        date_field("loaned_on"),
        date_field("due_back_on"),
        optional_text_field("returned_on"),
        status_field(KEY_LOAN_STATUSES, "out"),
    ),
    status_field="status",
    transitions={
        "out": ("returned", "lost"),
        "returned": (),
        "lost": (),
    },
    order_by="due_back_on, id",
)

UNIFORM_ITEM_SPEC = EntitySpec(
    name="uniform-item",
    table="uniform_items",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("garment"),
        text_field("size"),
        int_field("stock_on_hand", minimum=0, default=0),
        int_field("reorder_level", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        status_field(("active", "retired"), "active"),
    ),
    status_field="status",
    transitions={"active": ("retired",), "retired": ("active",)},
    order_by="garment, size, id",
)

UNIFORM_ISSUE_STATUSES = ("issued", "partially_returned", "returned", "written_off")

UNIFORM_ISSUE_SPEC = EntitySpec(
    name="uniform-issue",
    table="uniform_issues",
    fields=(
        code_field(),
        ref_field("item_id", "uniform-item"),
        text_field("holder_name"),
        int_field("quantity", minimum=1, default=1),
        int_field("returned_quantity", minimum=0, default=0),
        date_field("issued_on"),
        optional_text_field("returned_on"),
        status_field(UNIFORM_ISSUE_STATUSES, "issued"),
    ),
    status_field="status",
    transitions={
        "issued": ("partially_returned", "returned", "written_off"),
        "partially_returned": ("returned", "written_off"),
        "returned": (),
        "written_off": (),
    },
    order_by="issued_on, id",
)

INSPECTION_STATUSES = ("planned", "completed", "cancelled")

FACILITY_INSPECTION_SPEC = EntitySpec(
    name="facility-inspection",
    table="facility_inspections",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("schedule_id", "service-schedule"),
        optional_ref_field("party_id", "party"),
        text_field("area"),
        date_field("inspected_on"),
        int_field("checks_total", minimum=0, default=0),
        int_field("checks_passed", minimum=0, default=0),
        bp_field("score_bp"),
        status_field(INSPECTION_STATUSES, "planned"),
    ),
    status_field="status",
    transitions={
        "planned": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="inspected_on, id",
)

SERVICE_SPECS = (
    SERVICE_SCHEDULE_SPEC,
    SERVICE_VISIT_SPEC,
    SECURITY_PATROL_SPEC,
    SITE_KEY_SPEC,
    KEY_LOAN_SPEC,
    UNIFORM_ITEM_SPEC,
    UNIFORM_ISSUE_SPEC,
    FACILITY_INSPECTION_SPEC,
)


def register_services(registry: SpecRegistry) -> None:
    for spec in SERVICE_SPECS:
        registry.register(spec)
