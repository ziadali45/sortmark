"""Paper and cardboard schema: grades, bales, pulping, shipments.

Migration versions are global and append-only; paper and
cardboard recycling owns 90 to 92. Weights are integer grams so
moisture correction stays exact from a laboratory sample to a
full bale, money is integer cents and shares are integer basis
points, matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    Migration,
)

PAPER_MIGRATIONS: tuple[Migration, ...] = (
    (
        90,
        [
            "CREATE TABLE paper_grades ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "family TEXT NOT NULL DEFAULT 'mixed', "
            "moisture_limit_bp INTEGER NOT NULL DEFAULT 1200, "
            "target_moisture_bp INTEGER NOT NULL DEFAULT 1000, "
            "prohibitives_limit_bp INTEGER NOT NULL DEFAULT 100, "
            "outthrow_limit_bp INTEGER NOT NULL DEFAULT 300, "
            "base_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE paper_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "grade_id INTEGER NOT NULL REFERENCES paper_grades(id), "
            "supplier TEXT NOT NULL, "
            "received_on TEXT NOT NULL, "
            "gross_g INTEGER NOT NULL DEFAULT 0, "
            "tare_g INTEGER NOT NULL DEFAULT 0, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "prohibitives_bp INTEGER NOT NULL DEFAULT 0, "
            "outthrow_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE INDEX idx_paper_grades_facility ON paper_grades (facility_id, status)",
            "CREATE INDEX idx_paper_bales_facility ON paper_bales (facility_id, received_on)",
            "CREATE INDEX idx_paper_bales_grade ON paper_bales (grade_id, status)",
        ],
    ),
    (
        91,
        [
            "CREATE TABLE pulper_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER NOT NULL REFERENCES paper_bales(id), "
            "charged_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_g INTEGER NOT NULL DEFAULT 0, "
            "input_dry_g INTEGER NOT NULL DEFAULT 0, "
            "water_litres INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'charged')",
            "CREATE TABLE fibre_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "grade_id INTEGER NOT NULL REFERENCES paper_grades(id), "
            "pulper_batch_id INTEGER REFERENCES pulper_batches(id), "
            "produced_on TEXT NOT NULL, "
            "capacity_g INTEGER NOT NULL DEFAULT 500000000, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "stock_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "brightness_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE TABLE moisture_tests ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER REFERENCES paper_bales(id), "
            "fibre_lot_id INTEGER REFERENCES fibre_lots(id), "
            "tested_on TEXT NOT NULL, "
            "tester TEXT NOT NULL, "
            "sample_wet_g INTEGER NOT NULL DEFAULT 0, "
            "sample_dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE repulp_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "pulper_batch_id INTEGER NOT NULL REFERENCES pulper_batches(id), "
            "fibre_lot_id INTEGER NOT NULL REFERENCES fibre_lots(id), "
            "run_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_g INTEGER NOT NULL DEFAULT 0, "
            "fibre_g INTEGER NOT NULL DEFAULT 0, "
            "reject_g INTEGER NOT NULL DEFAULT 0, "
            "loss_g INTEGER NOT NULL DEFAULT 0, "
            "yield_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'completed')",
            "CREATE INDEX idx_pulper_batches_bale ON pulper_batches (bale_id, charged_on)",
            "CREATE INDEX idx_fibre_lots_grade ON fibre_lots (grade_id, status)",
            "CREATE INDEX idx_moisture_tests_bale ON moisture_tests (bale_id, tested_on)",
            "CREATE INDEX idx_repulp_runs_batch ON repulp_runs (pulper_batch_id, run_on)",
        ],
    ),
    (
        92,
        [
            "CREATE TABLE paper_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "fibre_lot_id INTEGER NOT NULL REFERENCES fibre_lots(id), "
            "buyer TEXT NOT NULL, "
            "shipped_on TEXT NOT NULL, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "billable_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "prohibitives_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "gross_cents INTEGER NOT NULL DEFAULT 0, "
            "deduction_cents INTEGER NOT NULL DEFAULT 0, "
            "haul_cents INTEGER NOT NULL DEFAULT 0, "
            "net_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'dispatched')",
            "CREATE TABLE reject_loads ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "repulp_run_id INTEGER REFERENCES repulp_runs(id), "
            "destination TEXT NOT NULL, "
            "removed_on TEXT NOT NULL, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "disposal_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE INDEX idx_paper_shipments_facility "
            "ON paper_shipments (facility_id, shipped_on)",
            "CREATE INDEX idx_paper_shipments_lot ON paper_shipments (fibre_lot_id, status)",
            "CREATE INDEX idx_reject_loads_facility ON reject_loads (facility_id, removed_on)",
            "CREATE INDEX idx_reject_loads_run ON reject_loads (repulp_run_id, status)",
        ],
    ),
)
