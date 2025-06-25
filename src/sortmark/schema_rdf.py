"""RDF and aggregates schema: feedstock, bales, lots, targets.

Migration versions are global and append-only; RDF owns 102
to 104. Weights are integer grams, shares integer basis
points, calorific values integer kilojoules per kilogram and
money integer cents, matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    CODE_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PLANNED_STATUS,
    RECEIVED_STATUS,
    TOTAL_CENTS_COLUMN,
    Migration,
)

RDF_MIGRATIONS: tuple[Migration, ...] = (
    (
        102,
        [
            "CREATE TABLE rdf_feedstocks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'mixed', "
            "received_on TEXT NOT NULL, "
            "gross_grams INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "chlorine_bp INTEGER NOT NULL DEFAULT 0, "
            "inert_bp INTEGER NOT NULL DEFAULT 0, "
            "expected_rdf_grams INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + RECEIVED_STATUS,
            "CREATE TABLE rdf_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "rdf_feedstock_id INTEGER REFERENCES rdf_feedstocks(id), "
            "label TEXT NOT NULL, "
            "started_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_grams INTEGER NOT NULL DEFAULT 0, "
            "rdf_grams INTEGER NOT NULL DEFAULT 0, "
            "aggregate_grams INTEGER NOT NULL DEFAULT 0, "
            "fines_grams INTEGER NOT NULL DEFAULT 0, "
            "reject_grams INTEGER NOT NULL DEFAULT 0, " + PLANNED_STATUS,
            "CREATE TABLE rdf_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "rdf_batch_id INTEGER REFERENCES rdf_batches(id), "
            "label TEXT NOT NULL, "
            "grade TEXT NOT NULL DEFAULT 'standard', "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "volume_litres INTEGER NOT NULL DEFAULT 0, "
            "calorific_kj_per_kg INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "chlorine_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE INDEX idx_rdf_feedstocks_facility ON rdf_feedstocks (facility_id, status)",
            "CREATE INDEX idx_rdf_feedstocks_category ON rdf_feedstocks (category, received_on)",
            "CREATE INDEX idx_rdf_batches_facility ON rdf_batches (facility_id, status)",
            "CREATE INDEX idx_rdf_bales_facility ON rdf_bales (facility_id, status)",
        ],
    ),
    (
        103,
        [
            "CREATE TABLE aggregate_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "rdf_batch_id INTEGER REFERENCES rdf_batches(id), "
            "label TEXT NOT NULL, "
            "aggregate_type TEXT NOT NULL DEFAULT 'mixed_rubble', "
            "grading TEXT NOT NULL DEFAULT 'medium', "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "fines_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE fines_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "rdf_batch_id INTEGER REFERENCES rdf_batches(id), "
            "label TEXT NOT NULL, "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "organic_bp INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "disposal_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE calorific_tests ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "rdf_bale_id INTEGER NOT NULL REFERENCES rdf_bales(id), "
            "label TEXT NOT NULL, "
            "method TEXT NOT NULL DEFAULT 'bomb', "
            "tested_on TEXT NOT NULL, "
            "calorific_kj_per_kg INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "chlorine_bp INTEGER NOT NULL DEFAULT 0, "
            "ash_bp INTEGER NOT NULL DEFAULT 0, "
            "fee_cents INTEGER NOT NULL DEFAULT 0, " + TOTAL_CENTS_COLUMN + DRAFT_STATUS,
            "CREATE INDEX idx_aggregate_lots_facility ON aggregate_lots (facility_id, status)",
            "CREATE INDEX idx_aggregate_lots_type ON aggregate_lots (aggregate_type, grading)",
            "CREATE INDEX idx_fines_lots_facility ON fines_lots (facility_id, status)",
            "CREATE INDEX idx_calorific_tests_bale ON calorific_tests (rdf_bale_id, status)",
        ],
    ),
    (
        104,
        [
            "CREATE TABLE rdf_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "destination TEXT NOT NULL, "
            "shipped_on TEXT NOT NULL, "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "bales INTEGER NOT NULL DEFAULT 0, "
            "value_cents INTEGER NOT NULL DEFAULT 0, "
            "freight_cents INTEGER NOT NULL DEFAULT 0, "
            "handling_bp INTEGER NOT NULL DEFAULT 0, " + TOTAL_CENTS_COLUMN + PLANNED_STATUS,
            "CREATE TABLE rdf_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "target_grams INTEGER NOT NULL DEFAULT 0, "
            "achieved_grams INTEGER NOT NULL DEFAULT 0, "
            "attainment_bp INTEGER NOT NULL DEFAULT 0, "
            "bonus_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + DRAFT_STATUS,
            "CREATE INDEX idx_rdf_shipments_facility ON rdf_shipments (facility_id, status)",
            "CREATE INDEX idx_rdf_shipments_date ON rdf_shipments (shipped_on, status)",
            "CREATE INDEX idx_rdf_targets_facility ON rdf_targets (facility_id, status)",
            "CREATE INDEX idx_rdf_targets_period ON rdf_targets (starts_on, ends_on)",
        ],
    ),
)
