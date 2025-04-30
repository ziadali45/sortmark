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
    (
        97,
        [
            "CREATE TABLE crumb_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES tyre_sources(id), "
            "shred_batch_id INTEGER REFERENCES shred_batches(id), "
            "produced_on TEXT NOT NULL, "
            "weight_grams INTEGER NOT NULL DEFAULT 0, "
            "mesh_size INTEGER NOT NULL DEFAULT 0, "
            "purity_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'produced')",
            "CREATE TABLE steel_wire_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "shred_batch_id INTEGER REFERENCES shred_batches(id), "
            "produced_on TEXT NOT NULL, "
            "weight_grams INTEGER NOT NULL DEFAULT 0, "
            "purity_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'produced')",
            "CREATE TABLE textile_fluff_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "shred_batch_id INTEGER REFERENCES shred_batches(id), "
            "produced_on TEXT NOT NULL, "
            "weight_grams INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'produced')",
            "CREATE INDEX idx_crumb_lots_facility ON crumb_lots (facility_id, status)",
            "CREATE INDEX idx_crumb_lots_source ON crumb_lots (source_id, status)",
            "CREATE INDEX idx_crumb_lots_shred ON crumb_lots (shred_batch_id, status)",
            "CREATE INDEX idx_steel_wire_lots_facility "
            "ON steel_wire_lots (facility_id, status)",
            "CREATE INDEX idx_steel_wire_lots_shred "
            "ON steel_wire_lots (shred_batch_id, status)",
            "CREATE INDEX idx_textile_fluff_lots_facility "
            "ON textile_fluff_lots (facility_id, status)",
            "CREATE INDEX idx_textile_fluff_lots_shred "
            "ON textile_fluff_lots (shred_batch_id, status)",
        ],
    ),
    (
        98,
        [
            "CREATE TABLE rubber_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "crumb_lot_id INTEGER REFERENCES crumb_lots(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + "product_kind TEXT NOT NULL DEFAULT 'crumb', "
            "planned_on TEXT NOT NULL, "
            "weight_grams INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE tyre_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "period_start TEXT NOT NULL, "
            "period_days INTEGER NOT NULL DEFAULT 365, "
            "target_grams INTEGER NOT NULL DEFAULT 0, "
            "achieved_grams INTEGER NOT NULL DEFAULT 0, "
            "attainment_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE INDEX idx_rubber_shipments_facility "
            "ON rubber_shipments (facility_id, status)",
            "CREATE INDEX idx_rubber_shipments_crumb "
            "ON rubber_shipments (crumb_lot_id, status)",
            "CREATE INDEX idx_tyre_targets_facility "
            "ON tyre_targets (facility_id, period_start)",
            "CREATE INDEX idx_tyre_targets_status ON tyre_targets (status, period_start)",
        ],
    ),
)
