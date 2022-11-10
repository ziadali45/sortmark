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

from sortmark.store import Migration

ENV_MIGRATIONS: tuple[Migration, ...] = (
    (
        10,
        [
            "CREATE TABLE disposal_sites ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "kind TEXT NOT NULL, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "city TEXT NOT NULL DEFAULT '', "
            "rate_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "gate_fee_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_bp INTEGER NOT NULL DEFAULT 0, "
            "capacity_kg_per_day INTEGER NOT NULL DEFAULT 0, "
            "permit_ref TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE residue_loads ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "disposal_site_id INTEGER NOT NULL REFERENCES disposal_sites(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "gross_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "dispatched_on TEXT NOT NULL, "
            "accepted_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE INDEX idx_residue_loads_site_month "
            "ON residue_loads (disposal_site_id, dispatched_on)",
            "CREATE INDEX idx_residue_loads_facility ON residue_loads (facility_id, status)",
            "CREATE TABLE emission_readings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "parameter TEXT NOT NULL, "
            "value_milli INTEGER NOT NULL, "
            "limit_milli INTEGER NOT NULL, "
            "source TEXT NOT NULL DEFAULT '', "
            "measured_on TEXT NOT NULL, "
            "classification TEXT NOT NULL DEFAULT 'unclassified', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_emission_readings_param "
            "ON emission_readings (facility_id, parameter, measured_on)",
        ],
    ),
    (
        11,
        [
            "CREATE TABLE effluent_samples ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "parameter TEXT NOT NULL, "
            "value_milli INTEGER NOT NULL, "
            "limit_milli INTEGER NOT NULL, "
            "sample_point TEXT NOT NULL DEFAULT '', "
            "sampled_on TEXT NOT NULL, "
            "retest_due_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_effluent_samples_param "
            "ON effluent_samples (facility_id, parameter, sampled_on)",
            "CREATE TABLE noise_readings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "location TEXT NOT NULL, "
            "decibel_tenths INTEGER NOT NULL, "
            "limit_tenths INTEGER NOT NULL DEFAULT 700, "
            "period TEXT NOT NULL DEFAULT 'day', "
            "measured_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_noise_readings_facility ON noise_readings (facility_id, measured_on)",
            "CREATE TABLE permit_conditions ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "title TEXT NOT NULL, "
            "category TEXT NOT NULL, "
            "due_on TEXT NOT NULL, "
            "frequency_days INTEGER NOT NULL DEFAULT 0, "
            "last_done_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_permit_conditions_due "
            "ON permit_conditions (facility_id, status, due_on)",
        ],
    ),
)
