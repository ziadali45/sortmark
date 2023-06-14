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
    (
        28,
        [
            "CREATE TABLE test_results ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "test_id INTEGER NOT NULL REFERENCES lab_tests(id), "
            "sample_id INTEGER NOT NULL REFERENCES lab_samples(id), "
            "parameter TEXT NOT NULL, "
            "unit TEXT NOT NULL DEFAULT 'bp', "
            "measured_value INTEGER NOT NULL DEFAULT 0, "
            "limit_value INTEGER NOT NULL DEFAULT 0, "
            "deviation_value INTEGER NOT NULL DEFAULT 0, "
            "deviation_bp INTEGER NOT NULL DEFAULT 0, "
            "verdict TEXT NOT NULL DEFAULT 'pass', "
            "recorded_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE quality_certificates ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "shipment_id INTEGER NOT NULL REFERENCES shipments(id), "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "sample_id INTEGER REFERENCES lab_samples(id), "
            "issued_on TEXT NOT NULL DEFAULT '', "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "result_count INTEGER NOT NULL DEFAULT 0, "
            "pass_count INTEGER NOT NULL DEFAULT 0, "
            "marginal_count INTEGER NOT NULL DEFAULT 0, "
            "fail_count INTEGER NOT NULL DEFAULT 0, "
            "worst_deviation_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE calibration_checks ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "equipment_id INTEGER REFERENCES equipment(id), "
            "instrument_name TEXT NOT NULL, "
            "parameter TEXT NOT NULL, "
            "unit TEXT NOT NULL DEFAULT 'bp', "
            "reference_value INTEGER NOT NULL DEFAULT 0, "
            "measured_value INTEGER NOT NULL DEFAULT 0, "
            "deviation_value INTEGER NOT NULL DEFAULT 0, "
            "tolerance_value INTEGER NOT NULL DEFAULT 0, "
            "verdict TEXT NOT NULL DEFAULT 'pass', "
            "checked_on TEXT NOT NULL, "
            "next_due_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_test_results_sample ON test_results (sample_id, status)",
            "CREATE INDEX idx_test_results_test ON test_results (test_id)",
            "CREATE INDEX idx_test_results_parameter ON test_results (parameter, verdict, status)",
            "CREATE INDEX idx_quality_certificates_shipment "
            "ON quality_certificates (shipment_id, status)",
            "CREATE INDEX idx_quality_certificates_party ON quality_certificates (party_id)",
            "CREATE INDEX idx_calibration_checks_facility "
            "ON calibration_checks (facility_id, checked_on)",
            "CREATE INDEX idx_calibration_checks_due ON calibration_checks (next_due_on, status)",
        ],
    ),
    (
        29,
        [
            "CREATE TABLE buyer_claims ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "shipment_id INTEGER NOT NULL REFERENCES shipments(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "certificate_id INTEGER REFERENCES quality_certificates(id), "
            "claim_kind TEXT NOT NULL DEFAULT 'contamination', "
            "claimed_on TEXT NOT NULL, "
            "claimed_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "excess_bp INTEGER NOT NULL DEFAULT 0, "
            "deduction_bp INTEGER NOT NULL DEFAULT 0, "
            "claimed_cents INTEGER NOT NULL DEFAULT 0, "
            "assessed_cents INTEGER NOT NULL DEFAULT 0, "
            "approved_cents INTEGER NOT NULL DEFAULT 0, "
            "decision TEXT NOT NULL DEFAULT '', "
            "decided_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE TABLE claim_evidence ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "claim_id INTEGER NOT NULL REFERENCES buyer_claims(id), "
            "sample_id INTEGER REFERENCES lab_samples(id), "
            "result_id INTEGER REFERENCES test_results(id), "
            "evidence_kind TEXT NOT NULL DEFAULT 'lab_report', "
            "reference TEXT NOT NULL, "
            "received_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE INDEX idx_buyer_claims_shipment ON buyer_claims (shipment_id, status)",
            "CREATE INDEX idx_buyer_claims_party ON buyer_claims (party_id, claimed_on)",
            "CREATE INDEX idx_buyer_claims_certificate ON buyer_claims (certificate_id)",
            "CREATE INDEX idx_claim_evidence_claim ON claim_evidence (claim_id, status)",
            "CREATE INDEX idx_lab_samples_status_taken ON lab_samples (status, taken_on)",
            "CREATE INDEX idx_lab_tests_status ON lab_tests (status, parameter)",
            "CREATE INDEX idx_quality_certificates_expiry "
            "ON quality_certificates (status, expires_on)",
            "CREATE INDEX idx_calibration_checks_equipment ON calibration_checks (equipment_id)",
        ],
    ),
)
