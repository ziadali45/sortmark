"""Carbon accounting schema: factors, inventories, offsets, targets.

Migration versions are global and append-only; carbon accounting
owns 75 to 77. Emissions are integer kilograms of CO2e, activity
quantities milli-units and emission factors milli-kilograms per
unit, so a computed figure is exact and reproducible. Money is
integer cents and percentages integer basis points, matching the
entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    PERIOD_START_COLUMN,
    RECORDED_STATUS,
    Migration,
)

CARBON_MIGRATIONS: tuple[Migration, ...] = (
    (
        75,
        [
            "CREATE TABLE emission_factors ("
            + ID_COLUMN
            + CODE_COLUMN
            + "facility_id INTEGER REFERENCES facilities(id), "
            "label TEXT NOT NULL, "
            "scope TEXT NOT NULL DEFAULT 'scope1', "
            "category TEXT NOT NULL, "
            "unit TEXT NOT NULL, "
            "factor_milli_kg_per_unit INTEGER NOT NULL DEFAULT 0, "
            "valid_from TEXT NOT NULL, "
            "valid_to TEXT NOT NULL DEFAULT '', "
            "source TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE ghg_inventories ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            + PERIOD_START_COLUMN
            + "period_days INTEGER NOT NULL DEFAULT 365, "
            "base_year INTEGER NOT NULL DEFAULT 2025, "
            "scope1_kg INTEGER NOT NULL DEFAULT 0, "
            "scope2_kg INTEGER NOT NULL DEFAULT 0, "
            "scope3_kg INTEGER NOT NULL DEFAULT 0, "
            "total_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE carbon_activities ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "factor_id INTEGER NOT NULL REFERENCES emission_factors(id), "
            "inventory_id INTEGER REFERENCES ghg_inventories(id), "
            "activity_on TEXT NOT NULL, "
            "scope TEXT NOT NULL DEFAULT 'scope1', "
            "category TEXT NOT NULL, "
            "quantity_milliunits INTEGER NOT NULL DEFAULT 0, "
            "factor_milli_kg_per_unit INTEGER NOT NULL DEFAULT 0, "
            "kg_co2e INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_emission_factors_scope ON emission_factors (scope, status)",
            "CREATE INDEX idx_ghg_inventories_facility ON ghg_inventories (facility_id, status)",
            "CREATE INDEX idx_carbon_activities_facility "
            "ON carbon_activities (facility_id, activity_on)",
            "CREATE INDEX idx_carbon_activities_inventory "
            "ON carbon_activities (inventory_id, scope, status)",
        ],
    ),
    (
        76,
        [
            "CREATE TABLE offset_credits ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "registry TEXT NOT NULL, "
            "vintage_year INTEGER NOT NULL DEFAULT 2025, "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "retired_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "total_cost_cents INTEGER NOT NULL DEFAULT 0, "
            "purchased_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'held')",
            "CREATE TABLE offset_retirements ("
            + ID_COLUMN
            + CODE_COLUMN
            + "credit_id INTEGER NOT NULL REFERENCES offset_credits(id), "
            "inventory_id INTEGER REFERENCES ghg_inventories(id), "
            "retired_on TEXT NOT NULL, "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "beneficiary TEXT NOT NULL, "
            "reason TEXT NOT NULL, " + RECORDED_STATUS,
            "CREATE TABLE reduction_projects ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'energy_efficiency', "
            "starts_on TEXT NOT NULL, "
            "expected_annual_saving_kg INTEGER NOT NULL DEFAULT 0, "
            "realised_saving_kg INTEGER NOT NULL DEFAULT 0, "
            "capex_cents INTEGER NOT NULL DEFAULT 0, "
            "annual_saving_cents INTEGER NOT NULL DEFAULT 0, "
            "lifetime_years INTEGER NOT NULL DEFAULT 10, "
            "status TEXT NOT NULL DEFAULT 'proposed')",
            "CREATE INDEX idx_offset_credits_facility ON offset_credits (facility_id, status)",
            "CREATE INDEX idx_offset_retirements_credit ON offset_retirements (credit_id, status)",
            "CREATE INDEX idx_reduction_projects_facility "
            "ON reduction_projects (facility_id, status)",
        ],
    ),
    (
        77,
        [
            "CREATE TABLE verification_statements ("
            + ID_COLUMN
            + CODE_COLUMN
            + "inventory_id INTEGER NOT NULL REFERENCES ghg_inventories(id), "
            "verifier TEXT NOT NULL, "
            "issued_on TEXT NOT NULL, "
            "opinion TEXT NOT NULL DEFAULT 'unqualified', "
            "materiality_bp INTEGER NOT NULL DEFAULT 500, "
            "verified_kg INTEGER NOT NULL DEFAULT 0, "
            "discrepancy_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE carbon_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "base_year INTEGER NOT NULL DEFAULT 2025, "
            "base_kg INTEGER NOT NULL DEFAULT 0, "
            "target_year INTEGER NOT NULL DEFAULT 2030, "
            "reduction_bp INTEGER NOT NULL DEFAULT 0, "
            "target_kg INTEGER NOT NULL DEFAULT 0, "
            "current_kg INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE INDEX idx_verification_inventory "
            "ON verification_statements (inventory_id, status)",
            "CREATE INDEX idx_carbon_targets_facility ON carbon_targets (facility_id, status)",
        ],
    ),
)
