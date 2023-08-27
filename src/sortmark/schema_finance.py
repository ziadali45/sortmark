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
)
