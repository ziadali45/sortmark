"""Inbound quality schema: scorecards, audits, appeals, sampling.

Versions 18, 19 and 20. Version 18 covers supplier scorecards and
contamination audits. Version 19 covers audit findings and load
rejection appeals. Version 20 covers sampling plans and the sampling
events they schedule. Weights are integer kilograms, money integer
cents and rates integer basis points, matching the rest of the
schema, so every stored figure can be reproduced from its inputs.
Scorecards and audits reference the existing party, facility and
material records; findings and appeals reference existing loads and
quality samples rather than copying them.
"""

from __future__ import annotations

from sortmark.store import Migration

INBOUND_MIGRATIONS: tuple[Migration, ...] = (
    (
        18,
        [
            "CREATE TABLE supplier_scorecards ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "load_count INTEGER NOT NULL DEFAULT 0, "
            "accepted_count INTEGER NOT NULL DEFAULT 0, "
            "rejected_count INTEGER NOT NULL DEFAULT 0, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "accepted_kg INTEGER NOT NULL DEFAULT 0, "
            "rejected_kg INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "acceptance_bp INTEGER NOT NULL DEFAULT 0, "
            "grade TEXT NOT NULL DEFAULT 'ungraded', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_scorecards_party_period "
            "ON supplier_scorecards (party_id, facility_id, period_start, period_end)",
            "CREATE INDEX idx_scorecards_status ON supplier_scorecards (status, grade)",
            "CREATE TABLE contamination_audits ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "auditor TEXT NOT NULL, "
            "scheduled_on TEXT NOT NULL, "
            "started_on TEXT NOT NULL DEFAULT '', "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "sample_count INTEGER NOT NULL DEFAULT 0, "
            "finding_count INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE INDEX idx_audits_facility_status "
            "ON contamination_audits (facility_id, status, scheduled_on)",
            "CREATE INDEX idx_audits_party ON contamination_audits (party_id, scheduled_on)",
        ],
    ),
    (
        19,
        [
            "CREATE TABLE audit_findings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "audit_id INTEGER NOT NULL REFERENCES contamination_audits(id), "
            "load_id INTEGER REFERENCES inbound_loads(id), "
            "sample_id INTEGER REFERENCES quality_samples(id), "
            "category TEXT NOT NULL, "
            "severity TEXT NOT NULL DEFAULT 'minor', "
            "title TEXT NOT NULL, "
            "due_on TEXT NOT NULL, "
            "corrective_action TEXT NOT NULL DEFAULT '', "
            "closed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_findings_audit ON audit_findings (audit_id, status)",
            "CREATE INDEX idx_findings_due ON audit_findings (status, due_on)",
            "CREATE TABLE rejection_appeals ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "load_id INTEGER NOT NULL REFERENCES inbound_loads(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "grounds TEXT NOT NULL, "
            "fee_cents INTEGER NOT NULL DEFAULT 0, "
            "reversal_cents INTEGER NOT NULL DEFAULT 0, "
            "reversal_bp INTEGER NOT NULL DEFAULT 0, "
            "outcome TEXT NOT NULL DEFAULT 'pending', "
            "lodged_on TEXT NOT NULL, "
            "decided_on TEXT NOT NULL DEFAULT '', "
            "decision_note TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'submitted')",
            "CREATE INDEX idx_appeals_load ON rejection_appeals (load_id, status)",
            "CREATE INDEX idx_appeals_party ON rejection_appeals (party_id, lodged_on)",
        ],
    ),
    (
        20,
        [
            "CREATE TABLE sampling_plans ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "expected_period_kg INTEGER NOT NULL DEFAULT 0, "
            "period_days INTEGER NOT NULL DEFAULT 30, "
            "sample_kg INTEGER NOT NULL DEFAULT 0, "
            "samples_per_period INTEGER NOT NULL DEFAULT 0, "
            "interval_days INTEGER NOT NULL DEFAULT 0, "
            "min_load_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_sampling_plans_scope "
            "ON sampling_plans (facility_id, material_id, status)",
            "CREATE TABLE sampling_events ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "plan_id INTEGER NOT NULL REFERENCES sampling_plans(id), "
            "load_id INTEGER REFERENCES inbound_loads(id), "
            "sample_id INTEGER REFERENCES quality_samples(id), "
            "due_on TEXT NOT NULL, "
            "collected_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'due')",
            "CREATE INDEX idx_sampling_events_plan ON sampling_events (plan_id, status)",
            "CREATE INDEX idx_sampling_events_due ON sampling_events (status, due_on)",
        ],
    ),
)
