"""Textile and fibre recovery schema: sources, lots, grades, bales.

Migration versions are global and append-only; textile recovery
owns 78 to 80. Weights are integer kilograms, money integer
cents and shares integer basis points, matching the entity
specs. A lot snapshots its fibre composition in basis points so
the blend that was received is the blend that was sorted, even
if a grade definition is revised later.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    RECORDED_STATUS,
    Migration,
)

TEXTILES_MIGRATIONS: tuple[Migration, ...] = (
    (
        78,
        [
            "CREATE TABLE textile_sources ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'charity_bank', "
            "expected_kg_per_week INTEGER NOT NULL DEFAULT 0, "
            "contamination_limit_bp INTEGER NOT NULL DEFAULT 1500, " + ACTIVE_STATUS,
            "CREATE TABLE textile_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES textile_sources(id), "
            "received_on TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "cotton_bp INTEGER NOT NULL DEFAULT 0, "
            "polyester_bp INTEGER NOT NULL DEFAULT 0, "
            "wool_bp INTEGER NOT NULL DEFAULT 0, "
            "other_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE TABLE fibre_grades (" + ID_COLUMN + CODE_COLUMN + "label TEXT NOT NULL, "
            "fibre TEXT NOT NULL DEFAULT 'cotton', "
            "min_purity_bp INTEGER NOT NULL DEFAULT 8000, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_textile_sources_facility ON textile_sources (facility_id, status)",
            "CREATE INDEX idx_textile_lots_facility ON textile_lots (facility_id, received_on)",
            "CREATE INDEX idx_textile_lots_source ON textile_lots (source_id, status)",
            "CREATE INDEX idx_fibre_grades_fibre ON fibre_grades (fibre, status)",
        ],
    ),
    (
        79,
        [
            "CREATE TABLE sorting_line_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER NOT NULL REFERENCES textile_lots(id), "
            "run_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "reuse_kg INTEGER NOT NULL DEFAULT 0, "
            "rag_kg INTEGER NOT NULL DEFAULT 0, "
            "fibre_kg INTEGER NOT NULL DEFAULT 0, "
            "residue_kg INTEGER NOT NULL DEFAULT 0, "
            "minutes INTEGER NOT NULL DEFAULT 0, "
            "yield_bp INTEGER NOT NULL DEFAULT 0, "
            "throughput_kg_per_hour INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE garment_reuse_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER NOT NULL REFERENCES textile_lots(id), "
            "graded_on TEXT NOT NULL, "
            "reuse_grade TEXT NOT NULL DEFAULT 'standard', "
            "wear_score_bp INTEGER NOT NULL DEFAULT 0, "
            "item_count INTEGER NOT NULL DEFAULT 0, "
            "weight_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'graded')",
            "CREATE TABLE rag_cutting_orders ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER NOT NULL REFERENCES textile_lots(id), "
            "ordered_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "output_kg INTEGER NOT NULL DEFAULT 0, "
            "waste_kg INTEGER NOT NULL DEFAULT 0, "
            "yield_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE INDEX idx_sorting_runs_facility ON sorting_line_runs (facility_id, run_on)",
            "CREATE INDEX idx_sorting_runs_lot ON sorting_line_runs (lot_id, status)",
            "CREATE INDEX idx_reuse_batches_lot ON garment_reuse_batches (lot_id, status)",
            "CREATE INDEX idx_reuse_batches_grade ON garment_reuse_batches (reuse_grade, status)",
            "CREATE INDEX idx_rag_orders_facility ON rag_cutting_orders (facility_id, status)",
            "CREATE INDEX idx_rag_orders_lot ON rag_cutting_orders (lot_id, status)",
        ],
    ),
    (
        80,
        [
            "CREATE TABLE fibre_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "grade_id INTEGER NOT NULL REFERENCES fibre_grades(id), "
            "lot_id INTEGER REFERENCES textile_lots(id), "
            "produced_on TEXT NOT NULL, "
            "weight_kg INTEGER NOT NULL DEFAULT 0, "
            "purity_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'pressed')",
            "CREATE TABLE textile_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "period_start TEXT NOT NULL, "
            "period_days INTEGER NOT NULL DEFAULT 365, "
            "target_kg INTEGER NOT NULL DEFAULT 0, "
            "current_kg INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE INDEX idx_fibre_bales_facility ON fibre_bales (facility_id, status)",
            "CREATE INDEX idx_fibre_bales_grade ON fibre_bales (grade_id, status)",
            "CREATE INDEX idx_fibre_bales_lot ON fibre_bales (lot_id, status)",
            "CREATE INDEX idx_textile_targets_facility ON textile_targets (facility_id, status)",
        ],
    ),
)
