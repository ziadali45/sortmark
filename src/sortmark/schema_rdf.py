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
)
