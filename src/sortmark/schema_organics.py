"""Organics and composting schema: feedstock, windrows, dispatch.

Migration versions are global and append-only; organics owns 69
to 71. Weights are integer kilograms, moisture and gas shares
integer basis points, temperatures tenths of a degree Celsius,
and dispatch money integer cents, matching the entity specs.
"""

from sortmark.store import (
    CODE_COLUMN,
    CONTAMINATION_BP_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    INPUT_KG_COLUMN,
    LABEL_COLUMN,
    MOISTURE_BP_COLUMN,
    OPERATOR_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PARTY_ID_COLUMN,
    PLANNED_STATUS,
    PRICE_PER_TONNE_COLUMN,
    RECEIVED_ON_COLUMN,
    RECEIVED_STATUS,
    RECORDED_STATUS,
    TOTAL_CENTS_COLUMN,
    Migration,
)

ORGANICS_MIGRATIONS: tuple[Migration, ...] = (
    (
        69,
        [
            "CREATE TABLE feedstock_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + LABEL_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'mixed', "
            + RECEIVED_ON_COLUMN
            + "wet_kg INTEGER NOT NULL DEFAULT 0, "
            + MOISTURE_BP_COLUMN
            + "carbon_bp INTEGER NOT NULL DEFAULT 0, "
            "nitrogen_bp INTEGER NOT NULL DEFAULT 0, " + CONTAMINATION_BP_COLUMN + RECEIVED_STATUS,
            "CREATE TABLE windrows ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "formed_on TEXT NOT NULL, "
            "initial_kg INTEGER NOT NULL DEFAULT 0, "
            "current_kg INTEGER NOT NULL DEFAULT 0, "
            "length_m INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'forming')",
            "CREATE TABLE windrow_turnings ("
            + ID_COLUMN
            + CODE_COLUMN
            + "windrow_id INTEGER NOT NULL REFERENCES windrows(id), "
            "turned_on TEXT NOT NULL, "
            + OPERATOR_COLUMN
            + "temp_before_c_x10 INTEGER NOT NULL DEFAULT 0, "
            "temp_after_c_x10 INTEGER NOT NULL DEFAULT 0, "
            + MOISTURE_BP_COLUMN
            + "water_added_litres INTEGER NOT NULL DEFAULT 0, "
            + RECORDED_STATUS,
            "CREATE INDEX idx_feedstock_facility ON feedstock_batches (facility_id, status)",
            "CREATE INDEX idx_windrows_facility ON windrows (facility_id, status)",
            "CREATE INDEX idx_turnings_windrow ON windrow_turnings (windrow_id, turned_on)",
        ],
    ),
    (
        70,
        [
            "CREATE TABLE compost_screenings ("
            + ID_COLUMN
            + CODE_COLUMN
            + "windrow_id INTEGER NOT NULL REFERENCES windrows(id), "
            "screened_on TEXT NOT NULL, "
            + OPERATOR_COLUMN
            + INPUT_KG_COLUMN
            + "fine_kg INTEGER NOT NULL DEFAULT 0, "
            "oversize_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "screen_mm INTEGER NOT NULL DEFAULT 10, " + RECORDED_STATUS,
            "CREATE TABLE compost_quality_tests ("
            + ID_COLUMN
            + CODE_COLUMN
            + "windrow_id INTEGER NOT NULL REFERENCES windrows(id), "
            "tested_on TEXT NOT NULL, "
            "tester TEXT NOT NULL, "
            + MOISTURE_BP_COLUMN
            + "organic_matter_bp INTEGER NOT NULL DEFAULT 0, "
            "germination_bp INTEGER NOT NULL DEFAULT 0, "
            "stability_index INTEGER NOT NULL DEFAULT 0, "
            "pathogen_result TEXT NOT NULL DEFAULT 'pending', " + RECORDED_STATUS,
            "CREATE TABLE digestate_tanks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "capacity_litres INTEGER NOT NULL DEFAULT 50000, "
            "current_litres INTEGER NOT NULL DEFAULT 0, "
            "solids_bp INTEGER NOT NULL DEFAULT 0, "
            "emptied_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'in_service')",
            "CREATE INDEX idx_screenings_windrow ON compost_screenings (windrow_id, screened_on)",
            "CREATE INDEX idx_compost_quality_windrow "
            "ON compost_quality_tests (windrow_id, tested_on)",
            "CREATE INDEX idx_digestate_facility ON digestate_tanks (facility_id, status)",
        ],
    ),
    (
        71,
        [
            "CREATE TABLE biogas_readings ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "digestate_tank_id INTEGER REFERENCES digestate_tanks(id), "
            "read_on TEXT NOT NULL, "
            "reader TEXT NOT NULL, "
            "methane_bp INTEGER NOT NULL DEFAULT 0, "
            "co2_bp INTEGER NOT NULL DEFAULT 0, "
            "flow_m3 INTEGER NOT NULL DEFAULT 0, "
            "pressure_mbar INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE compost_dispatches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PARTY_ID_COLUMN
            + "windrow_id INTEGER REFERENCES windrows(id), "
            "dispatched_on TEXT NOT NULL, "
            "kg INTEGER NOT NULL DEFAULT 0, "
            "grade TEXT NOT NULL DEFAULT 'standard', "
            + PRICE_PER_TONNE_COLUMN
            + TOTAL_CENTS_COLUMN
            + PLANNED_STATUS,
            "CREATE INDEX idx_biogas_facility ON biogas_readings (facility_id, read_on)",
            "CREATE INDEX idx_dispatches_facility ON compost_dispatches (facility_id, status)",
            "CREATE INDEX idx_dispatches_party ON compost_dispatches (party_id, dispatched_on)",
        ],
    ),
)
