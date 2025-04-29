"""Tyre and rubber recycling schema: sources, lots, shredding.

Migration versions are global and append-only; tyre and
rubber recycling owns 96 to 98. Weights are integer grams,
money integer cents (prices per kilogram) and shares integer
basis points, matching the entity specs. A tyre lot snapshots
its wear grade, usable grams and price at receipt so the
source terms that graded it are the terms it carries into
shredding, even if the source definition is revised later.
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

TYRES_MIGRATIONS: tuple[Migration, ...] = (
    (
        96,
        [
            "CREATE TABLE tyre_sources (" + ID_COLUMN + CODE_COLUMN + "label TEXT NOT NULL, "
            "source_kind TEXT NOT NULL DEFAULT 'garage', "
            "wear_limit_bp INTEGER NOT NULL DEFAULT 8500, "
            "min_crumb_purity_bp INTEGER NOT NULL DEFAULT 9200, "
            "lot_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "crumb_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "steel_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "fluff_price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE tyre_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES tyre_sources(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + "received_on TEXT NOT NULL, "
            "tyre_count INTEGER NOT NULL DEFAULT 0, "
            "gross_grams INTEGER NOT NULL DEFAULT 0, "
            "wear_bp INTEGER NOT NULL DEFAULT 0, "
            "usable_grams INTEGER NOT NULL DEFAULT 0, "
            "wear_grade TEXT NOT NULL DEFAULT 'standard', "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE TABLE shred_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "tyre_lot_id INTEGER NOT NULL REFERENCES tyre_lots(id), "
            "shredded_on TEXT NOT NULL, "
            "input_grams INTEGER NOT NULL DEFAULT 0, "
            "crumb_grams INTEGER NOT NULL DEFAULT 0, "
            "steel_grams INTEGER NOT NULL DEFAULT 0, "
            "fluff_grams INTEGER NOT NULL DEFAULT 0, "
            "waste_grams INTEGER NOT NULL DEFAULT 0, "
            "crumb_share_bp INTEGER NOT NULL DEFAULT 0, "
            "steel_share_bp INTEGER NOT NULL DEFAULT 0, "
            "fluff_share_bp INTEGER NOT NULL DEFAULT 0, "
            "minutes INTEGER NOT NULL DEFAULT 0, "
            "throughput_grams_per_hour INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_tyre_sources_kind ON tyre_sources (source_kind, status)",
            "CREATE INDEX idx_tyre_lots_facility ON tyre_lots (facility_id, received_on)",
            "CREATE INDEX idx_tyre_lots_source ON tyre_lots (source_id, status)",
            "CREATE INDEX idx_shred_batches_facility "
            "ON shred_batches (facility_id, shredded_on)",
            "CREATE INDEX idx_shred_batches_lot ON shred_batches (tyre_lot_id, status)",
        ],
    ),
)
