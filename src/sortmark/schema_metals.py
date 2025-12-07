"""Scrap metals schema: sources, lots, separation, bales, targets.

Migration versions are global and append-only; metals owns 84
to 86. Weights are integer kilograms, moisture, contamination
and ferrous shares integer basis points, dimensions integer
millimetres, bale density integer kilograms per cubic metre and
money integer cents (prices in cents per kilogram), matching
the entity specs.
"""

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    CONTAMINATION_BP_COLUMN,
    DRAFT_STATUS,
    DUE_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    INPUT_KG_COLUMN,
    LABEL_COLUMN,
    MOISTURE_BP_COLUMN,
    OPEN_STATUS,
    OPERATOR_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PERIOD_END_COLUMN,
    PERIOD_START_COLUMN,
    PLANNED_STATUS,
    PRICE_PER_KG_COLUMN,
    RECEIVED_ON_COLUMN,
    RECEIVED_STATUS,
    RECORDED_STATUS,
    RUN_ON_COLUMN,
    TOTAL_CENTS_COLUMN,
    Migration,
)

METALS_MIGRATIONS: tuple[Migration, ...] = (
    (
        84,
        [
            "CREATE TABLE metal_sources ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + LABEL_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'mixed', "
            "contracted_kg_per_month INTEGER NOT NULL DEFAULT 0, "
            "expected_ferrous_bp INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE metal_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "metal_source_id INTEGER NOT NULL REFERENCES metal_sources(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + LABEL_COLUMN
            + "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            + RECEIVED_ON_COLUMN
            + "gross_kg INTEGER NOT NULL DEFAULT 0, "
            + MOISTURE_BP_COLUMN
            + CONTAMINATION_BP_COLUMN
            + "ferrous_bp INTEGER NOT NULL DEFAULT 0, "
            + PRICE_PER_KG_COLUMN
            + TOTAL_CENTS_COLUMN
            + RECEIVED_STATUS,
            "CREATE TABLE metal_grades ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            "grade TEXT NOT NULL DEFAULT 'mixed', "
            + PRICE_PER_KG_COLUMN
            + "max_contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "max_moisture_bp INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE INDEX idx_metal_sources_facility ON metal_sources (facility_id, status)",
            "CREATE INDEX idx_metal_lots_facility ON metal_lots (facility_id, status)",
            "CREATE INDEX idx_metal_lots_source ON metal_lots (metal_source_id, received_on)",
            "CREATE INDEX idx_metal_grades_facility ON metal_grades (facility_id, status)",
        ],
    ),
    (
        85,
        [
            "CREATE TABLE magnet_separation_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + "metal_lot_id INTEGER NOT NULL REFERENCES metal_lots(id), "
            + RUN_ON_COLUMN
            + OPERATOR_COLUMN
            + INPUT_KG_COLUMN
            + "ferrous_kg INTEGER NOT NULL DEFAULT 0, "
            "nonferrous_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "magnet_strength_mt INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE eddy_current_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + "metal_lot_id INTEGER NOT NULL REFERENCES metal_lots(id), "
            + RUN_ON_COLUMN
            + OPERATOR_COLUMN
            + INPUT_KG_COLUMN
            + "recovered_kg INTEGER NOT NULL DEFAULT 0, "
            "residue_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "rotor_hz INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE shear_orders ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "metal_lot_id INTEGER REFERENCES metal_lots(id), "
            "metal_grade_id INTEGER REFERENCES metal_grades(id), "
            + LABEL_COLUMN
            + "ordered_on TEXT NOT NULL, "
            + DUE_ON_COLUMN
            + INPUT_KG_COLUMN
            + "output_kg INTEGER NOT NULL DEFAULT 0, "
            "scrap_kg INTEGER NOT NULL DEFAULT 0, "
            "target_length_mm INTEGER NOT NULL DEFAULT 0, " + PLANNED_STATUS,
            "CREATE INDEX idx_magnet_runs_lot ON magnet_separation_runs (metal_lot_id, run_on)",
            "CREATE INDEX idx_eddy_runs_lot ON eddy_current_runs (metal_lot_id, run_on)",
            "CREATE INDEX idx_shear_orders_facility ON shear_orders (facility_id, status)",
        ],
    ),
    (
        86,
        [
            "CREATE TABLE metal_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "metal_lot_id INTEGER REFERENCES metal_lots(id), "
            "metal_grade_id INTEGER REFERENCES metal_grades(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + LABEL_COLUMN
            + "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            "baled_on TEXT NOT NULL, "
            "kg INTEGER NOT NULL DEFAULT 0, "
            "length_mm INTEGER NOT NULL DEFAULT 0, "
            "width_mm INTEGER NOT NULL DEFAULT 0, "
            "height_mm INTEGER NOT NULL DEFAULT 0, "
            "density_kg_per_m3 INTEGER NOT NULL DEFAULT 0, "
            + PRICE_PER_KG_COLUMN
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE metal_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "target_kg INTEGER NOT NULL DEFAULT 0, "
            "actual_kg INTEGER NOT NULL DEFAULT 0, "
            "target_recovery_bp INTEGER NOT NULL DEFAULT 0, " + OPEN_STATUS,
            "CREATE INDEX idx_metal_bales_facility ON metal_bales (facility_id, status)",
            "CREATE INDEX idx_metal_bales_type ON metal_bales (metal_type, baled_on)",
            "CREATE INDEX idx_metal_targets_facility ON metal_targets (facility_id, status)",
        ],
    ),
)
