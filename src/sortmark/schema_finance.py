"""Finance planning schema.

Migration versions are global and append-only; the finance slice
owns versions 36 to 38. Cost centres own budgets made of planned
lines; accruals recognise cost before cash moves and reverse
exactly; capital projects are approved through threshold gates,
spent against, then capitalised as fixed assets that depreciate
straight-line to a residual value; forecast revisions restate a
budget line's expected outturn without rewriting its plan. Money
is integer cents and shares integer basis points throughout.
References are real foreign keys, and optional links (an accrual
not tied to one budget line, an asset bought outside a capital
project, a forecast revision at whole-budget level) are nullable
rather than sentinel ids. A reversal accrual points at the accrual
it reverses through ``reversal_of_id`` on its own table.

Indexes follow the report access paths: budgets and lines by cost
centre and fiscal year, accruals by centre and planned reversal
date, projects and spends by centre and status, assets by centre,
depreciation by asset and period end, and forecast revisions by
budget and line. No table stores a derived total that the domain
layer cannot reproduce from its children in exact cents.
"""

from sortmark.store import (
    ACTIVE_STATUS,
    AMOUNT_CENTS_COLUMN,
    CODE_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    NAME_COLUMN,
    PERIOD_END_COLUMN,
    PERIOD_START_COLUMN,
    PROPOSED_STATUS,
    RECORDED_STATUS,
    STARTS_ON_COLUMN,
    TITLE_COLUMN,
    TOTAL_CENTS_COLUMN,
    Migration,
)

FINANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        36,
        [
            "CREATE TABLE cost_centres ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + NAME_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'operations', "
            "manager_name TEXT NOT NULL DEFAULT '', "
            "allocation_weight_bp INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE budgets ("
            + ID_COLUMN
            + CODE_COLUMN
            + "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            + TITLE_COLUMN
            + "fiscal_year INTEGER NOT NULL DEFAULT 2027, "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + TOTAL_CENTS_COLUMN
            + DRAFT_STATUS,
            "CREATE TABLE budget_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "budget_id INTEGER NOT NULL REFERENCES budgets(id), "
            "category TEXT NOT NULL DEFAULT 'other', "
            "description TEXT NOT NULL, "
            "planned_cents INTEGER NOT NULL DEFAULT 0, "
            "actual_cents INTEGER NOT NULL DEFAULT 0, "
            "forecast_cents INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE INDEX idx_cost_centres_facility ON cost_centres (facility_id, status)",
            "CREATE INDEX idx_budgets_centre ON budgets (cost_centre_id, status)",
            "CREATE INDEX idx_budgets_year ON budgets (fiscal_year, status)",
            "CREATE INDEX idx_budget_lines_budget ON budget_lines (budget_id, status)",
            "CREATE INDEX idx_budget_lines_category ON budget_lines (category)",
        ],
    ),
    (
        37,
        [
            "CREATE TABLE accruals ("
            + ID_COLUMN
            + CODE_COLUMN
            + "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "budget_line_id INTEGER REFERENCES budget_lines(id), "
            "kind TEXT NOT NULL DEFAULT 'expense', "
            "description TEXT NOT NULL, " + AMOUNT_CENTS_COLUMN + "accrued_on TEXT NOT NULL, "
            "reversal_on TEXT NOT NULL DEFAULT '', "
            "reversed_on TEXT NOT NULL DEFAULT '', "
            "reversal_of_id INTEGER REFERENCES accruals(id), "
            "status TEXT NOT NULL DEFAULT 'posted')",
            "CREATE TABLE capex_projects ("
            + ID_COLUMN
            + CODE_COLUMN
            + "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            + TITLE_COLUMN
            + "category TEXT NOT NULL DEFAULT 'equipment', "
            "requested_cents INTEGER NOT NULL DEFAULT 0, "
            "approved_cents INTEGER NOT NULL DEFAULT 0, "
            "spent_cents INTEGER NOT NULL DEFAULT 0, "
            "contingency_bp INTEGER NOT NULL DEFAULT 1000, "
            + STARTS_ON_COLUMN
            + "ends_on TEXT NOT NULL DEFAULT '', "
            "approval_level TEXT NOT NULL DEFAULT '', " + PROPOSED_STATUS,
            "CREATE TABLE capex_spends ("
            + ID_COLUMN
            + CODE_COLUMN
            + "project_id INTEGER NOT NULL REFERENCES capex_projects(id), "
            "description TEXT NOT NULL, " + AMOUNT_CENTS_COLUMN + "spent_on TEXT NOT NULL, "
            "supplier_name TEXT NOT NULL DEFAULT '', " + RECORDED_STATUS,
            "CREATE INDEX idx_accruals_centre ON accruals (cost_centre_id, status)",
            "CREATE INDEX idx_accruals_line ON accruals (budget_line_id)",
            "CREATE INDEX idx_accruals_reversal ON accruals (status, reversal_on)",
            "CREATE INDEX idx_capex_projects_centre ON capex_projects (cost_centre_id, status)",
            "CREATE INDEX idx_capex_spends_project ON capex_spends (project_id, status)",
        ],
    ),
    (
        38,
        [
            "CREATE TABLE fixed_assets ("
            + ID_COLUMN
            + CODE_COLUMN
            + "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "capex_project_id INTEGER REFERENCES capex_projects(id), "
            + NAME_COLUMN
            + "category TEXT NOT NULL DEFAULT 'plant', "
            "acquired_on TEXT NOT NULL, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "residual_cents INTEGER NOT NULL DEFAULT 0, "
            "useful_life_months INTEGER NOT NULL DEFAULT 60, "
            "accumulated_cents INTEGER NOT NULL DEFAULT 0, "
            "months_depreciated INTEGER NOT NULL DEFAULT 0, "
            "disposal_proceeds_cents INTEGER NOT NULL DEFAULT 0, "
            "disposed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'in_service')",
            "CREATE TABLE depreciation_entries ("
            + ID_COLUMN
            + CODE_COLUMN
            + "asset_id INTEGER NOT NULL REFERENCES fixed_assets(id), "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "months INTEGER NOT NULL DEFAULT 1, "
            + AMOUNT_CENTS_COLUMN
            + "accumulated_after_cents INTEGER NOT NULL DEFAULT 0, "
            "book_value_after_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'posted')",
            "CREATE TABLE forecast_revisions ("
            + ID_COLUMN
            + CODE_COLUMN
            + "budget_id INTEGER NOT NULL REFERENCES budgets(id), "
            "budget_line_id INTEGER REFERENCES budget_lines(id), "
            "revised_on TEXT NOT NULL, "
            "reason TEXT NOT NULL, "
            "previous_forecast_cents INTEGER NOT NULL DEFAULT 0, "
            "new_forecast_cents INTEGER NOT NULL DEFAULT 0, "
            "delta_cents INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE INDEX idx_fixed_assets_centre ON fixed_assets (cost_centre_id, status)",
            "CREATE INDEX idx_fixed_assets_project ON fixed_assets (capex_project_id)",
            "CREATE INDEX idx_depreciation_asset ON depreciation_entries (asset_id, status)",
            "CREATE INDEX idx_depreciation_period ON depreciation_entries (period_end)",
            "CREATE INDEX idx_forecast_budget ON forecast_revisions (budget_id, status)",
            "CREATE INDEX idx_forecast_line ON forecast_revisions (budget_line_id)",
        ],
    ),
)
