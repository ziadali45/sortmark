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

from __future__ import annotations

from sortmark.store import Migration

FINANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        36,
        [
            "CREATE TABLE cost_centres ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "name TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'operations', "
            "manager_name TEXT NOT NULL DEFAULT '', "
            "allocation_weight_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE budgets ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "title TEXT NOT NULL, "
            "fiscal_year INTEGER NOT NULL DEFAULT 2027, "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE budget_lines ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "budget_id INTEGER NOT NULL REFERENCES budgets(id), "
            "category TEXT NOT NULL DEFAULT 'other', "
            "description TEXT NOT NULL, "
            "planned_cents INTEGER NOT NULL DEFAULT 0, "
            "actual_cents INTEGER NOT NULL DEFAULT 0, "
            "forecast_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "budget_line_id INTEGER REFERENCES budget_lines(id), "
            "kind TEXT NOT NULL DEFAULT 'expense', "
            "description TEXT NOT NULL, "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "accrued_on TEXT NOT NULL, "
            "reversal_on TEXT NOT NULL DEFAULT '', "
            "reversed_on TEXT NOT NULL DEFAULT '', "
            "reversal_of_id INTEGER REFERENCES accruals(id), "
            "status TEXT NOT NULL DEFAULT 'posted')",
            "CREATE TABLE capex_projects ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "title TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'equipment', "
            "requested_cents INTEGER NOT NULL DEFAULT 0, "
            "approved_cents INTEGER NOT NULL DEFAULT 0, "
            "spent_cents INTEGER NOT NULL DEFAULT 0, "
            "contingency_bp INTEGER NOT NULL DEFAULT 1000, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL DEFAULT '', "
            "approval_level TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'proposed')",
            "CREATE TABLE capex_spends ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "project_id INTEGER NOT NULL REFERENCES capex_projects(id), "
            "description TEXT NOT NULL, "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "spent_on TEXT NOT NULL, "
            "supplier_name TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "cost_centre_id INTEGER NOT NULL REFERENCES cost_centres(id), "
            "capex_project_id INTEGER REFERENCES capex_projects(id), "
            "name TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'plant', "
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "asset_id INTEGER NOT NULL REFERENCES fixed_assets(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "months INTEGER NOT NULL DEFAULT 1, "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "accumulated_after_cents INTEGER NOT NULL DEFAULT 0, "
            "book_value_after_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'posted')",
            "CREATE TABLE forecast_revisions ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "budget_id INTEGER NOT NULL REFERENCES budgets(id), "
            "budget_line_id INTEGER REFERENCES budget_lines(id), "
            "revised_on TEXT NOT NULL, "
            "reason TEXT NOT NULL, "
            "previous_forecast_cents INTEGER NOT NULL DEFAULT 0, "
            "new_forecast_cents INTEGER NOT NULL DEFAULT 0, "
            "delta_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_fixed_assets_centre ON fixed_assets (cost_centre_id, status)",
            "CREATE INDEX idx_fixed_assets_project ON fixed_assets (capex_project_id)",
            "CREATE INDEX idx_depreciation_asset ON depreciation_entries (asset_id, status)",
            "CREATE INDEX idx_depreciation_period ON depreciation_entries (period_end)",
            "CREATE INDEX idx_forecast_budget ON forecast_revisions (budget_id, status)",
            "CREATE INDEX idx_forecast_line ON forecast_revisions (budget_line_id)",
        ],
    ),
)
