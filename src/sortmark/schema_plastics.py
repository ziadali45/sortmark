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
)
