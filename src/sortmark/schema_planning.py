"""Production planning schema.

Migration versions are global and append-only; the planning slice
owns versions 42 to 44. A production plan states what a materials
recovery plant intends to sort in a horizon, line by line, before
any run happens: plan lines carry planned kilograms against a
sorting line and material, line-capacity rows state how many
minutes and kilograms a line can really take in a period, and
material forecasts and availability rows state what feedstock is
expected to arrive. Capacity reservations hold line minutes for a
plan line, planned downtime windows take minutes away again, and
variance reviews record where actuals drifted from plan and why.
Nothing here records a run, a shift or a repair — those stay in
their own domains; this slice is plan versus actual. Weights are
integer kilograms, durations integer minutes and rates integer
basis points throughout. References are real foreign keys, and
optional links are nullable rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

PLANNING_MIGRATIONS: tuple[Migration, ...] = (
    (
        42,
        [
            "CREATE TABLE production_plans ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "title TEXT NOT NULL, "
            "horizon TEXT NOT NULL DEFAULT 'weekly', "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "freeze_days INTEGER NOT NULL DEFAULT 2, "
            "variance_threshold_bp INTEGER NOT NULL DEFAULT 1000, "
            "planned_kg INTEGER NOT NULL DEFAULT 0, "
            "actual_kg INTEGER NOT NULL DEFAULT 0, "
            "frozen_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE plan_lines ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "plan_id INTEGER NOT NULL REFERENCES production_plans(id), "
            "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "planned_kg INTEGER NOT NULL DEFAULT 0, "
            "actual_kg INTEGER NOT NULL DEFAULT 0, "
            "planned_minutes INTEGER NOT NULL DEFAULT 0, "
            "sequence_no INTEGER NOT NULL DEFAULT 1, "
            "priority INTEGER NOT NULL DEFAULT 3, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "variance_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE line_capacities ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "available_minutes INTEGER NOT NULL DEFAULT 0, "
            "downtime_minutes INTEGER NOT NULL DEFAULT 0, "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "effective_capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "planned_kg INTEGER NOT NULL DEFAULT 0, "
            "utilisation_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_production_plans_facility "
            "ON production_plans (facility_id, status, starts_on)",
            "CREATE INDEX idx_plan_lines_plan ON plan_lines (plan_id, status)",
            "CREATE INDEX idx_plan_lines_line ON plan_lines (line_id, starts_on)",
            "CREATE INDEX idx_plan_lines_material ON plan_lines (material_id)",
            "CREATE INDEX idx_line_capacities_line "
            "ON line_capacities (line_id, starts_on, status)",
        ],
    ),
    (
        43,
        [
            "CREATE TABLE material_forecasts ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "method TEXT NOT NULL DEFAULT 'rolling_average', "
            "forecast_kg INTEGER NOT NULL DEFAULT 0, "
            "actual_kg INTEGER NOT NULL DEFAULT 0, "
            "confidence_bp INTEGER NOT NULL DEFAULT 7000, "
            "error_bp INTEGER NOT NULL DEFAULT 0, "
            "bias_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE material_availabilities ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "forecast_id INTEGER REFERENCES material_forecasts(id), "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "available_kg INTEGER NOT NULL DEFAULT 0, "
            "committed_kg INTEGER NOT NULL DEFAULT 0, "
            "shortage_kg INTEGER NOT NULL DEFAULT 0, "
            "coverage_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE capacity_reservations ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "plan_line_id INTEGER NOT NULL REFERENCES plan_lines(id), "
            "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "capacity_id INTEGER REFERENCES line_capacities(id), "
            "reserved_minutes INTEGER NOT NULL DEFAULT 0, "
            "reserved_kg INTEGER NOT NULL DEFAULT 0, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'held')",
            "CREATE INDEX idx_material_forecasts_material "
            "ON material_forecasts (material_id, starts_on, status)",
            "CREATE INDEX idx_material_forecasts_facility "
            "ON material_forecasts (facility_id, status)",
            "CREATE INDEX idx_material_availabilities_material "
            "ON material_availabilities (material_id, starts_on, status)",
            "CREATE INDEX idx_capacity_reservations_line "
            "ON capacity_reservations (line_id, starts_on, status)",
            "CREATE INDEX idx_capacity_reservations_plan_line "
            "ON capacity_reservations (plan_line_id, status)",
        ],
    ),
    (
        44,
        [
            "CREATE TABLE downtime_window_plans ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "capacity_id INTEGER REFERENCES line_capacities(id), "
            "kind TEXT NOT NULL DEFAULT 'planned_maintenance', "
            "reason TEXT NOT NULL, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "planned_minutes INTEGER NOT NULL DEFAULT 0, "
            "capacity_impact_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'proposed')",
            "CREATE TABLE plan_variance_reviews ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "plan_id INTEGER NOT NULL REFERENCES production_plans(id), "
            "plan_line_id INTEGER REFERENCES plan_lines(id), "
            "reviewed_on TEXT NOT NULL, "
            "planned_kg INTEGER NOT NULL DEFAULT 0, "
            "actual_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_bp INTEGER NOT NULL DEFAULT 0, "
            "cause TEXT NOT NULL DEFAULT 'other', "
            "action TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_downtime_window_plans_line "
            "ON downtime_window_plans (line_id, starts_on, status)",
            "CREATE INDEX idx_downtime_window_plans_capacity "
            "ON downtime_window_plans (capacity_id)",
            "CREATE INDEX idx_plan_variance_reviews_plan "
            "ON plan_variance_reviews (plan_id, status)",
            "CREATE INDEX idx_plan_variance_reviews_line "
            "ON plan_variance_reviews (plan_line_id)",
            "CREATE INDEX idx_capacity_reservations_capacity "
            "ON capacity_reservations (capacity_id)",
            "CREATE INDEX idx_material_availabilities_forecast "
            "ON material_availabilities (forecast_id)",
        ],
    ),
)
