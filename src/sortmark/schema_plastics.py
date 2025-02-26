"""Plastics recycling schema: resins, bales, wash, flake, pellets.

Migration versions are global and append-only; plastics
recycling owns 87 to 89. Weights are integer kilograms
(samples integer grams), money integer cents and shares
integer basis points, matching the entity specs. A bale
snapshots its grade, price and net kilograms at receipt so
the resin price that graded it is the price it carries into
washing, flaking and extrusion, even if the resin definition
is revised later.
"""

from __future__ import annotations

from sortmark.store import (
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    RECORDED_STATUS,
    Migration,
)

PLASTICS_MIGRATIONS: tuple[Migration, ...] = (
    (
        87,
        [
            "CREATE TABLE resin_types (" + ID_COLUMN + CODE_COLUMN + "label TEXT NOT NULL, "
            "resin_code TEXT NOT NULL DEFAULT 'pet', "
            "contamination_limit_bp INTEGER NOT NULL DEFAULT 800, "
            "min_purity_bp INTEGER NOT NULL DEFAULT 9000, "
            "bale_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "flake_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "pellet_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE plastic_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "resin_id INTEGER NOT NULL REFERENCES resin_types(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + "received_on TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "bale_grade TEXT NOT NULL DEFAULT 'standard', "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE TABLE contamination_samples ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER NOT NULL REFERENCES plastic_bales(id), "
            "sampled_on TEXT NOT NULL, "
            "sample_grams INTEGER NOT NULL DEFAULT 0, "
            "contaminant_grams INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "verdict TEXT NOT NULL DEFAULT 'pass', " + RECORDED_STATUS,
            "CREATE INDEX idx_resin_types_code ON resin_types (resin_code, status)",
            "CREATE INDEX idx_plastic_bales_facility ON plastic_bales (facility_id, received_on)",
            "CREATE INDEX idx_plastic_bales_resin ON plastic_bales (resin_id, status)",
            "CREATE INDEX idx_contamination_samples_bale "
            "ON contamination_samples (bale_id, status)",
            "CREATE INDEX idx_contamination_samples_facility "
            "ON contamination_samples (facility_id, sampled_on)",
        ],
    ),
    (
        88,
        [
            "CREATE TABLE wash_line_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER NOT NULL REFERENCES plastic_bales(id), "
            "run_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "washed_kg INTEGER NOT NULL DEFAULT 0, "
            "loss_kg INTEGER NOT NULL DEFAULT 0, "
            "minutes INTEGER NOT NULL DEFAULT 0, "
            "loss_bp INTEGER NOT NULL DEFAULT 0, "
            "throughput_kg_per_hour INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE flake_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER NOT NULL REFERENCES plastic_bales(id), "
            "produced_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "flake_kg INTEGER NOT NULL DEFAULT 0, "
            "fines_kg INTEGER NOT NULL DEFAULT 0, "
            "waste_kg INTEGER NOT NULL DEFAULT 0, "
            "yield_bp INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'produced')",
            "CREATE TABLE extrusion_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "flake_batch_id INTEGER NOT NULL REFERENCES flake_batches(id), "
            "run_on TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "pellet_kg INTEGER NOT NULL DEFAULT 0, "
            "scrap_kg INTEGER NOT NULL DEFAULT 0, "
            "minutes INTEGER NOT NULL DEFAULT 0, "
            "yield_bp INTEGER NOT NULL DEFAULT 0, "
            "throughput_kg_per_hour INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_wash_runs_facility ON wash_line_runs (facility_id, run_on)",
            "CREATE INDEX idx_wash_runs_bale ON wash_line_runs (bale_id, status)",
            "CREATE INDEX idx_flake_batches_facility ON flake_batches (facility_id, produced_on)",
            "CREATE INDEX idx_flake_batches_bale ON flake_batches (bale_id, status)",
            "CREATE INDEX idx_extrusion_runs_facility ON extrusion_runs (facility_id, run_on)",
            "CREATE INDEX idx_extrusion_runs_flake ON extrusion_runs (flake_batch_id, status)",
        ],
    ),
    (
        89,
        [
            "CREATE TABLE pellet_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "resin_id INTEGER NOT NULL REFERENCES resin_types(id), "
            "flake_batch_id INTEGER REFERENCES flake_batches(id), "
            "produced_on TEXT NOT NULL, "
            "weight_kg INTEGER NOT NULL DEFAULT 0, "
            "purity_bp INTEGER NOT NULL DEFAULT 0, "
            "melt_flow_tenths INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'produced')",
            "CREATE TABLE plastic_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "pellet_lot_id INTEGER REFERENCES pellet_lots(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + "planned_on TEXT NOT NULL, "
            "weight_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE INDEX idx_pellet_lots_facility ON pellet_lots (facility_id, status)",
            "CREATE INDEX idx_pellet_lots_resin ON pellet_lots (resin_id, status)",
            "CREATE INDEX idx_pellet_lots_flake ON pellet_lots (flake_batch_id, status)",
            "CREATE INDEX idx_plastic_shipments_facility "
            "ON plastic_shipments (facility_id, status)",
            "CREATE INDEX idx_plastic_shipments_pellet "
            "ON plastic_shipments (pellet_lot_id, status)",
        ],
    ),
)
