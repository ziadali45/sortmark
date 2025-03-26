"""E-waste dismantling schema: intakes, batches, lots, shipments.

Migration versions are global and append-only; e-waste owns 93
to 95. Weights are integer grams (devices and boards are light
enough that kilograms would round away real mass), shares
integer basis points and money integer cents, with prices in
cents per kilogram or per unit, matching the entity specs.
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

EWASTE_MIGRATIONS: tuple[Migration, ...] = (
    (
        93,
        [
            "CREATE TABLE device_intakes ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'mixed', "
            "received_on TEXT NOT NULL, "
            "units INTEGER NOT NULL DEFAULT 0, "
            "gross_grams INTEGER NOT NULL DEFAULT 0, "
            "data_bearing_units INTEGER NOT NULL DEFAULT 0, "
            "battery_units INTEGER NOT NULL DEFAULT 0, "
            "hazardous_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "expected_recovered_grams INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + RECEIVED_STATUS,
            "CREATE TABLE dismantle_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "device_intake_id INTEGER REFERENCES device_intakes(id), "
            "label TEXT NOT NULL, "
            "started_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "input_grams INTEGER NOT NULL DEFAULT 0, "
            "recovered_grams INTEGER NOT NULL DEFAULT 0, "
            "residue_grams INTEGER NOT NULL DEFAULT 0, "
            "hazardous_grams INTEGER NOT NULL DEFAULT 0, "
            "units_processed INTEGER NOT NULL DEFAULT 0, " + PLANNED_STATUS,
            "CREATE TABLE circuit_board_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "dismantle_batch_id INTEGER REFERENCES dismantle_batches(id), "
            "label TEXT NOT NULL, "
            "grade TEXT NOT NULL DEFAULT 'mixed', "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE INDEX idx_device_intakes_facility "
            "ON device_intakes (facility_id, status)",
            "CREATE INDEX idx_device_intakes_category "
            "ON device_intakes (category, received_on)",
            "CREATE INDEX idx_dismantle_batches_facility "
            "ON dismantle_batches (facility_id, status)",
            "CREATE INDEX idx_board_lots_facility "
            "ON circuit_board_lots (facility_id, status)",
        ],
    ),
)
