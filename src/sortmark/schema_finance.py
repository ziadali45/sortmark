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
)
