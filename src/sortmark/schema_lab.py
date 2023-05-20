"""Output quality lab and buyer-claim schema.

Migration versions are global and append-only; the lab slice owns
versions 27 to 29. Measured values are integers in the unit the row
declares (basis points or parts per million, never floats), money
is integer cents and weights integer kilograms or grams, matching
the rest of the schema. A spec limit is the contractual ceiling or
floor for one parameter of one material, optionally tightened for
one buyer. A lab sample is the physical portion taken from a bale
or shipment and tracked through chain of custody; lab tests and
their results hang off the sample, so every verdict traces back to
the bale or shipment it certifies. Quality certificates summarise
verified results for a shipment, buyer claims price a shortfall
against the same limits, claim evidence supports the decision, and
calibration checks prove the instruments behind the results were
reading true. References are real foreign keys; optional links (a
sample from a bale rather than a shipment, a test run without a
contractual limit) are nullable rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

LAB_MIGRATIONS: tuple[Migration, ...] = (
    (
        27,
        [
            "CREATE TABLE spec_limits ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "parameter TEXT NOT NULL, "
            "unit TEXT NOT NULL DEFAULT 'bp', "
            "direction TEXT NOT NULL DEFAULT 'max', "
            "limit_value INTEGER NOT NULL DEFAULT 0, "
            "tolerance_value INTEGER NOT NULL DEFAULT 0, "
            "effective_from TEXT NOT NULL, "
            "effective_to TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE lab_samples ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "bale_id INTEGER REFERENCES bales(id), "
            "shipment_id INTEGER REFERENCES shipments(id), "
            "sample_kind TEXT NOT NULL DEFAULT 'grab', "
            "taken_on TEXT NOT NULL, "
            "taken_by TEXT NOT NULL, "
            "weight_grams INTEGER NOT NULL DEFAULT 0, "
            "seal_ref TEXT NOT NULL DEFAULT '', "
            "received_on TEXT NOT NULL DEFAULT '', "
            "reported_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'collected')",
            "CREATE TABLE lab_tests ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "sample_id INTEGER NOT NULL REFERENCES lab_samples(id), "
            "spec_limit_id INTEGER REFERENCES spec_limits(id), "
            "parameter TEXT NOT NULL, "
            "method TEXT NOT NULL DEFAULT 'gravimetric', "
            "analyst TEXT NOT NULL DEFAULT '', "
            "started_on TEXT NOT NULL DEFAULT '', "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'queued')",
            "CREATE INDEX idx_spec_limits_material ON spec_limits (material_id, parameter, status)",
            "CREATE INDEX idx_spec_limits_party ON spec_limits (party_id)",
            "CREATE INDEX idx_lab_samples_shipment ON lab_samples (shipment_id, status)",
            "CREATE INDEX idx_lab_samples_bale ON lab_samples (bale_id)",
            "CREATE INDEX idx_lab_samples_facility ON lab_samples (facility_id, taken_on)",
            "CREATE INDEX idx_lab_tests_sample ON lab_tests (sample_id, status)",
            "CREATE INDEX idx_lab_tests_limit ON lab_tests (spec_limit_id)",
        ],
    ),
)
