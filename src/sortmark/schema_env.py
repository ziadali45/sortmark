"""Environment schema: residue disposal, emissions, effluent, noise.

Versions 10 and 11. Version 10 covers where residue goes (disposal
sites and the loads sent to them) and stack emission readings.
Version 11 covers effluent samples, boundary noise readings and the
permit conditions that tie the monitoring together. Measured values
are stored as integers: kilograms, cents, basis points, milli-units
for concentrations and tenths of a decibel for noise, so no float
ever reaches the database.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    DUE_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    NAME_COLUMN,
    OPEN_STATUS,
    OPTIONAL_MATERIAL_ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PARTY_ID_COLUMN,
    PLANNED_STATUS,
    RECORDED_STATUS,
    TITLE_COLUMN,
    Migration,
)

ENV_MIGRATIONS: tuple[Migration, ...] = (
    (
        10,
        [
            "CREATE TABLE disposal_sites ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "kind TEXT NOT NULL, "
            + PARTY_ID_COLUMN
            + "city TEXT NOT NULL DEFAULT '', "
            "rate_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "gate_fee_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_bp INTEGER NOT NULL DEFAULT 0, "
            "capacity_kg_per_day INTEGER NOT NULL DEFAULT 0, "
            "permit_ref TEXT NOT NULL DEFAULT '', " + ACTIVE_STATUS,
            "CREATE TABLE residue_loads ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "disposal_site_id INTEGER NOT NULL REFERENCES disposal_sites(id), "
            + OPTIONAL_MATERIAL_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "gross_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "dispatched_on TEXT NOT NULL, "
            "accepted_on TEXT NOT NULL DEFAULT '', " + PLANNED_STATUS,
            "CREATE INDEX idx_residue_loads_site_month "
            "ON residue_loads (disposal_site_id, dispatched_on)",
            "CREATE INDEX idx_residue_loads_facility ON residue_loads (facility_id, status)",
            "CREATE TABLE emission_readings ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "parameter TEXT NOT NULL, "
            "value_milli INTEGER NOT NULL, "
            "limit_milli INTEGER NOT NULL, "
            "source TEXT NOT NULL DEFAULT '', "
            "measured_on TEXT NOT NULL, "
            "classification TEXT NOT NULL DEFAULT 'unclassified', " + RECORDED_STATUS,
            "CREATE INDEX idx_emission_readings_param "
            "ON emission_readings (facility_id, parameter, measured_on)",
        ],
    ),
    (
        11,
        [
            "CREATE TABLE effluent_samples ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "parameter TEXT NOT NULL, "
            "value_milli INTEGER NOT NULL, "
            "limit_milli INTEGER NOT NULL, "
            "sample_point TEXT NOT NULL DEFAULT '', "
            "sampled_on TEXT NOT NULL, "
            "retest_due_on TEXT NOT NULL DEFAULT '', " + RECORDED_STATUS,
            "CREATE INDEX idx_effluent_samples_param "
            "ON effluent_samples (facility_id, parameter, sampled_on)",
            "CREATE TABLE noise_readings ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "location TEXT NOT NULL, "
            "decibel_tenths INTEGER NOT NULL, "
            "limit_tenths INTEGER NOT NULL DEFAULT 700, "
            "period TEXT NOT NULL DEFAULT 'day', "
            "measured_on TEXT NOT NULL, " + RECORDED_STATUS,
            "CREATE INDEX idx_noise_readings_facility ON noise_readings (facility_id, measured_on)",
            "CREATE TABLE permit_conditions ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + TITLE_COLUMN
            + "category TEXT NOT NULL, "
            + DUE_ON_COLUMN
            + "frequency_days INTEGER NOT NULL DEFAULT 0, "
            "last_done_on TEXT NOT NULL DEFAULT '', " + OPEN_STATUS,
            "CREATE INDEX idx_permit_conditions_due "
            "ON permit_conditions (facility_id, status, due_on)",
        ],
    ),
)
