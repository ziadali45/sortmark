"""Scrap metals schema: sources, lots, separation, bales, targets.

Migration versions are global and append-only; metals owns 84
to 86. Weights are integer kilograms, moisture, contamination
and ferrous shares integer basis points, dimensions integer
millimetres, bale density integer kilograms per cubic metre and
money integer cents (prices in cents per kilogram), matching
the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    OPEN_STATUS,
    OPTIONAL_PARTY_ID_COLUMN,
    PERIOD_END_COLUMN,
    PERIOD_START_COLUMN,
    PLANNED_STATUS,
    RECEIVED_STATUS,
    RECORDED_STATUS,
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
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'mixed', "
            "contracted_kg_per_month INTEGER NOT NULL DEFAULT 0, "
            "expected_ferrous_bp INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE metal_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "metal_source_id INTEGER NOT NULL REFERENCES metal_sources(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            "received_on TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "ferrous_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + RECEIVED_STATUS,
            "CREATE TABLE metal_grades ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            "grade TEXT NOT NULL DEFAULT 'mixed', "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "max_contamination_bp INTEGER NOT NULL DEFAULT 0, "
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
            "run_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "ferrous_kg INTEGER NOT NULL DEFAULT 0, "
            "nonferrous_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "magnet_strength_mt INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE eddy_current_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + "metal_lot_id INTEGER NOT NULL REFERENCES metal_lots(id), "
            "run_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "recovered_kg INTEGER NOT NULL DEFAULT 0, "
            "residue_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "rotor_hz INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE shear_orders ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "metal_lot_id INTEGER REFERENCES metal_lots(id), "
            "metal_grade_id INTEGER REFERENCES metal_grades(id), "
            "label TEXT NOT NULL, "
            "ordered_on TEXT NOT NULL, "
            "due_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "output_kg INTEGER NOT NULL DEFAULT 0, "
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
            + "label TEXT NOT NULL, "
            "metal_type TEXT NOT NULL DEFAULT 'mixed', "
            "baled_on TEXT NOT NULL, "
            "kg INTEGER NOT NULL DEFAULT 0, "
            "length_mm INTEGER NOT NULL DEFAULT 0, "
            "width_mm INTEGER NOT NULL DEFAULT 0, "
            "height_mm INTEGER NOT NULL DEFAULT 0, "
            "density_kg_per_m3 INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE metal_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "metal_type TEXT NOT NULL DEFAULT 'mixed', "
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
