"""Timber and wood recycling schema: sources, lots, chips, mulch.

Migration versions are global and append-only; timber and wood
recycling owns 99 to 101. Weights are integer grams so moisture
correction stays exact from a laboratory sample to a full load,
money is integer cents and shares are integer basis points,
matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    Migration,
)

TIMBER_MIGRATIONS: tuple[Migration, ...] = (
    (
        99,
        [
            "CREATE TABLE timber_sources ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "source_kind TEXT NOT NULL DEFAULT 'construction', "
            "max_grade_band TEXT NOT NULL DEFAULT 'painted', "
            "moisture_limit_bp INTEGER NOT NULL DEFAULT 3500, "
            "target_moisture_bp INTEGER NOT NULL DEFAULT 2000, "
            "contamination_limit_bp INTEGER NOT NULL DEFAULT 500, "
            "base_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "mulch_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "energy_cents_per_gj INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE timber_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES timber_sources(id), "
            "supplier TEXT NOT NULL, "
            "received_on TEXT NOT NULL, "
            "gross_g INTEGER NOT NULL DEFAULT 0, "
            "tare_g INTEGER NOT NULL DEFAULT 0, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "paint_bp INTEGER NOT NULL DEFAULT 0, "
            "treatment_bp INTEGER NOT NULL DEFAULT 0, "
            "grade_band TEXT NOT NULL DEFAULT 'clean', "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE INDEX idx_timber_sources_facility "
            "ON timber_sources (facility_id, status)",
            "CREATE INDEX idx_timber_lots_facility ON timber_lots (facility_id, received_on)",
            "CREATE INDEX idx_timber_lots_source ON timber_lots (source_id, status)",
        ],
    ),
    (
        100,
        [
            "CREATE TABLE chip_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER NOT NULL REFERENCES timber_lots(id), "
            "chipped_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_g INTEGER NOT NULL DEFAULT 0, "
            "input_dry_g INTEGER NOT NULL DEFAULT 0, "
            "screen_mm INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'chipping')",
            "CREATE TABLE chip_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES timber_sources(id), "
            "chip_batch_id INTEGER REFERENCES chip_batches(id), "
            "produced_on TEXT NOT NULL, "
            "capacity_g INTEGER NOT NULL DEFAULT 500000000, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "stock_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "ash_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE TABLE mulch_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES timber_sources(id), "
            "chip_batch_id INTEGER REFERENCES chip_batches(id), "
            "produced_on TEXT NOT NULL, "
            "capacity_g INTEGER NOT NULL DEFAULT 500000000, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "stock_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "colour TEXT NOT NULL DEFAULT 'natural', "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE TABLE contamination_checks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER REFERENCES timber_lots(id), "
            "chip_lot_id INTEGER REFERENCES chip_lots(id), "
            "checked_on TEXT NOT NULL, "
            "tester TEXT NOT NULL, "
            "sample_wet_g INTEGER NOT NULL DEFAULT 0, "
            "sample_dry_g INTEGER NOT NULL DEFAULT 0, "
            "contaminant_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_chip_batches_lot ON chip_batches (lot_id, chipped_on)",
            "CREATE INDEX idx_chip_lots_source ON chip_lots (source_id, status)",
            "CREATE INDEX idx_mulch_lots_source ON mulch_lots (source_id, status)",
            "CREATE INDEX idx_contamination_checks_lot "
            "ON contamination_checks (lot_id, checked_on)",
        ],
    ),
    (
        101,
        [
            "CREATE TABLE biomass_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "chip_lot_id INTEGER REFERENCES chip_lots(id), "
            "mulch_lot_id INTEGER REFERENCES mulch_lots(id), "
            "product TEXT NOT NULL DEFAULT 'chip', "
            "buyer TEXT NOT NULL, "
            "shipped_on TEXT NOT NULL, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "billable_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "ash_bp INTEGER NOT NULL DEFAULT 0, "
            "energy_mj INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "gross_cents INTEGER NOT NULL DEFAULT 0, "
            "deduction_cents INTEGER NOT NULL DEFAULT 0, "
            "haul_cents INTEGER NOT NULL DEFAULT 0, "
            "net_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'dispatched')",
            "CREATE TABLE timber_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "target_g INTEGER NOT NULL DEFAULT 0, "
            "achieved_g INTEGER NOT NULL DEFAULT 0, "
            "attainment_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_biomass_shipments_facility "
            "ON biomass_shipments (facility_id, shipped_on)",
            "CREATE INDEX idx_biomass_shipments_chip "
            "ON biomass_shipments (chip_lot_id, status)",
            "CREATE INDEX idx_biomass_shipments_mulch "
            "ON biomass_shipments (mulch_lot_id, status)",
            "CREATE INDEX idx_timber_targets_facility "
            "ON timber_targets (facility_id, starts_on)",
        ],
    ),
)
