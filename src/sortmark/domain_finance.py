"""Finance planning entity specs.

A cost centre at a facility owns an annual budget of planned
lines and carries an allocation weight for shared-cost apportionment.
Accruals recognise expense or revenue before cash moves and are
reversed by an equal opposite entry, never edited away. Capital
projects pass threshold approval gates, accumulate spend against
the approved sum, and capitalise into fixed assets that depreciate
straight-line to residual value over their useful life. Forecast
revisions restate a line's expected outturn with the previous
figure and exact delta kept for audit. Money is integer cents and
shares integer basis points throughout; status moves only through
the declared transitions.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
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

CENTRE_KINDS = ("operations", "maintenance", "logistics", "administration", "commercial")

CENTRE_STATUSES = ("active", "inactive", "closed")

COST_CENTRE_SPEC = EntitySpec(
    name="cost-centre",
    table="cost_centres",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("name"),
        choice_field("kind", CENTRE_KINDS, default="operations"),
        optional_text_field("manager_name"),
        bp_field("allocation_weight_bp"),
        status_field(CENTRE_STATUSES, "active"),
    ),
    status_field="status",
    transitions={
        "active": ("inactive", "closed"),
        "inactive": ("active", "closed"),
        "closed": (),
    },
    order_by="code, id",
)

BUDGET_STATUSES = ("draft", "approved", "active", "closed", "cancelled")

BUDGET_SPEC = EntitySpec(
    name="budget",
    table="budgets",
    fields=(
        code_field(),
        ref_field("cost_centre_id", "cost-centre"),
        text_field("title"),
        int_field("fiscal_year", minimum=2000, default=2027),
        date_field("period_start"),
        date_field("period_end"),
        cents_field("total_cents"),
        status_field(BUDGET_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("approved", "cancelled"),
        "approved": ("active", "cancelled"),
        "active": ("closed",),
        "closed": (),
        "cancelled": (),
    },
    order_by="fiscal_year, code, id",
)

LINE_CATEGORIES = (
    "labour",
    "energy",
    "consumables",
    "maintenance",
    "transport",
    "disposal",
    "insurance",
    "other",
)

LINE_STATUSES = ("draft", "active", "frozen", "closed")

BUDGET_LINE_SPEC = EntitySpec(
    name="budget-line",
    table="budget_lines",
    fields=(
        code_field(),
        ref_field("budget_id", "budget"),
        choice_field("category", LINE_CATEGORIES, default="other"),
        text_field("description"),
        cents_field("planned_cents"),
        cents_field("actual_cents"),
        cents_field("forecast_cents"),
        status_field(LINE_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "closed"),
        "active": ("frozen", "closed"),
        "frozen": ("active", "closed"),
        "closed": (),
    },
    order_by="category, code, id",
)

ACCRUAL_KINDS = ("expense", "revenue")

ACCRUAL_STATUSES = ("posted", "reversed", "void")

ACCRUAL_SPEC = EntitySpec(
    name="accrual",
    table="accruals",
    fields=(
        code_field(),
        ref_field("cost_centre_id", "cost-centre"),
        optional_ref_field("budget_line_id", "budget-line"),
        choice_field("kind", ACCRUAL_KINDS, default="expense"),
        text_field("description"),
        cents_field("amount_cents"),
        date_field("accrued_on"),
        optional_text_field("reversal_on"),
        optional_text_field("reversed_on"),
        optional_ref_field("reversal_of_id", "accrual"),
        status_field(ACCRUAL_STATUSES, "posted"),
    ),
    status_field="status",
    transitions={
        "posted": ("reversed", "void"),
        "reversed": (),
        "void": (),
    },
    order_by="accrued_on, code, id",
)

CAPEX_CATEGORIES = ("equipment", "vehicle", "building", "it", "other")

CAPEX_STATUSES = (
    "proposed",
    "under_review",
    "approved",
    "rejected",
    "in_progress",
    "completed",
    "cancelled",
)

APPROVAL_LEVELS = ("manager", "director", "board")

CAPEX_PROJECT_SPEC = EntitySpec(
    name="capex-project",
    table="capex_projects",
    fields=(
        code_field(),
        ref_field("cost_centre_id", "cost-centre"),
        text_field("title"),
        choice_field("category", CAPEX_CATEGORIES, default="equipment"),
        cents_field("requested_cents"),
        cents_field("approved_cents"),
        cents_field("spent_cents"),
        bp_field("contingency_bp", default=1000),
        date_field("starts_on"),
        optional_text_field("ends_on"),
        optional_text_field("approval_level"),
        status_field(CAPEX_STATUSES, "proposed"),
    ),
    status_field="status",
    transitions={
        "proposed": ("under_review", "cancelled"),
        "under_review": ("approved", "rejected", "cancelled"),
        "approved": ("in_progress", "cancelled"),
        "rejected": (),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="starts_on, code, id",
)

SPEND_STATUSES = ("recorded", "approved", "void")

CAPEX_SPEND_SPEC = EntitySpec(
    name="capex-spend",
    table="capex_spends",
    fields=(
        code_field(),
        ref_field("project_id", "capex-project"),
        text_field("description"),
        cents_field("amount_cents"),
        date_field("spent_on"),
        optional_text_field("supplier_name"),
        status_field(SPEND_STATUSES, "recorded"),
    ),
    status_field="status",
    transitions={
        "recorded": ("approved", "void"),
        "approved": ("void",),
        "void": (),
    },
    order_by="spent_on, code, id",
)
