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

Terminal statuses (closed, cancelled, rejected, reversed, void,
disposed, applied) have no outgoing transitions: finance history
is corrected by a new reversing or revising record, never by
rewinding a settled one.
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

ASSET_CATEGORIES = ("plant", "vehicle", "building", "it", "furniture", "other")

ASSET_STATUSES = ("in_service", "fully_depreciated", "disposed")

FIXED_ASSET_SPEC = EntitySpec(
    name="fixed-asset",
    table="fixed_assets",
    fields=(
        code_field(),
        ref_field("cost_centre_id", "cost-centre"),
        optional_ref_field("capex_project_id", "capex-project"),
        text_field("name"),
        choice_field("category", ASSET_CATEGORIES, default="plant"),
        date_field("acquired_on"),
        cents_field("cost_cents"),
        cents_field("residual_cents"),
        int_field("useful_life_months", minimum=1, default=60),
        cents_field("accumulated_cents"),
        int_field("months_depreciated", minimum=0, default=0),
        cents_field("disposal_proceeds_cents"),
        optional_text_field("disposed_on"),
        status_field(ASSET_STATUSES, "in_service"),
    ),
    status_field="status",
    transitions={
        "in_service": ("fully_depreciated", "disposed"),
        "fully_depreciated": ("disposed",),
        "disposed": (),
    },
    order_by="acquired_on, code, id",
)

DEPRECIATION_STATUSES = ("posted", "void")

DEPRECIATION_ENTRY_SPEC = EntitySpec(
    name="depreciation-entry",
    table="depreciation_entries",
    fields=(
        code_field(),
        ref_field("asset_id", "fixed-asset"),
        date_field("period_start"),
        date_field("period_end"),
        int_field("months", minimum=1, default=1),
        cents_field("amount_cents"),
        cents_field("accumulated_after_cents"),
        cents_field("book_value_after_cents"),
        status_field(DEPRECIATION_STATUSES, "posted"),
    ),
    status_field="status",
    transitions={
        "posted": ("void",),
        "void": (),
    },
    order_by="period_end, code, id",
)

REVISION_STATUSES = ("draft", "applied", "rejected")

FORECAST_REVISION_SPEC = EntitySpec(
    name="forecast-revision",
    table="forecast_revisions",
    fields=(
        code_field(),
        ref_field("budget_id", "budget"),
        optional_ref_field("budget_line_id", "budget-line"),
        date_field("revised_on"),
        text_field("reason"),
        cents_field("previous_forecast_cents"),
        cents_field("new_forecast_cents"),
        int_field("delta_cents", default=0),
        status_field(REVISION_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("applied", "rejected"),
        "applied": (),
        "rejected": (),
    },
    order_by="revised_on, code, id",
)

FINANCE_SPECS = (
    COST_CENTRE_SPEC,
    BUDGET_SPEC,
    BUDGET_LINE_SPEC,
    ACCRUAL_SPEC,
    CAPEX_PROJECT_SPEC,
    CAPEX_SPEND_SPEC,
    FIXED_ASSET_SPEC,
    DEPRECIATION_ENTRY_SPEC,
    FORECAST_REVISION_SPEC,
)


def register_finance(registry: SpecRegistry) -> None:
    for spec in FINANCE_SPECS:
        registry.register(spec)
