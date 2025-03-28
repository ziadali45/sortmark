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
    (
        94,
        [
            "CREATE TABLE battery_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "dismantle_batch_id INTEGER REFERENCES dismantle_batches(id), "
            "label TEXT NOT NULL, "
            "chemistry TEXT NOT NULL DEFAULT 'mixed', "
            "units INTEGER NOT NULL DEFAULT 0, "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "damaged_units INTEGER NOT NULL DEFAULT 0, "
            "state_of_charge_bp INTEGER NOT NULL DEFAULT 0, "
            "hazard_class TEXT NOT NULL DEFAULT 'low', "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE cable_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "dismantle_batch_id INTEGER REFERENCES dismantle_batches(id), "
            "label TEXT NOT NULL, "
            "cable_type TEXT NOT NULL DEFAULT 'mixed', "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "copper_bp INTEGER NOT NULL DEFAULT 0, "
            "insulation_bp INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE TABLE hazardous_components ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "dismantle_batch_id INTEGER REFERENCES dismantle_batches(id), "
            "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'other', "
            "units INTEGER NOT NULL DEFAULT 0, "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "disposal_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
            "CREATE INDEX idx_battery_lots_facility "
            "ON battery_lots (facility_id, status)",
            "CREATE INDEX idx_battery_lots_chemistry "
            "ON battery_lots (chemistry, hazard_class)",
            "CREATE INDEX idx_cable_lots_facility "
            "ON cable_lots (facility_id, status)",
            "CREATE INDEX idx_hazardous_facility "
            "ON hazardous_components (facility_id, status)",
        ],
    ),
    (
        95,
        [
            "CREATE TABLE ewaste_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "destination TEXT NOT NULL, "
            "shipped_on TEXT NOT NULL, "
            "grams INTEGER NOT NULL DEFAULT 0, "
            "value_cents INTEGER NOT NULL DEFAULT 0, "
            "freight_cents INTEGER NOT NULL DEFAULT 0, "
            "handling_bp INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + PLANNED_STATUS,
            "CREATE TABLE data_destruction_certs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "device_intake_id INTEGER NOT NULL REFERENCES device_intakes(id), "
            "label TEXT NOT NULL, "
            "method TEXT NOT NULL DEFAULT 'shred', "
            "units INTEGER NOT NULL DEFAULT 0, "
            "destroyed_on TEXT NOT NULL, "
            "fee_cents_per_unit INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + DRAFT_STATUS,
            "CREATE INDEX idx_ewaste_shipments_facility "
            "ON ewaste_shipments (facility_id, status)",
            "CREATE INDEX idx_ewaste_shipments_date "
            "ON ewaste_shipments (shipped_on, status)",
            "CREATE INDEX idx_destruction_certs_facility "
            "ON data_destruction_certs (facility_id, status)",
            "CREATE INDEX idx_destruction_certs_intake "
            "ON data_destruction_certs (device_intake_id, status)",
        ],
    ),
)
