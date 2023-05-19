"""Safety and compliance schema: permits, actions, risk, PPE, LOTO.

Migration versions are global and append-only; the safety slice owns
versions 24 to 26. Money is integer cents and percentages integer
basis points throughout, matching the rest of the schema. Dates are
ISO text, so expiry and overdue sweeps compare lexicographically in
SQL exactly as they do in Python. References are real foreign keys
to the existing facility, equipment, user, party and incident
records: safety work points at the plant and people already on file
rather than duplicating them. Optional links (a permit with no named
equipment, a hazard not yet tied to an assessment) are nullable
rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

SAFETY_MIGRATIONS: tuple[Migration, ...] = (
    (
        24,
        [
            "CREATE TABLE safety_permits ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "equipment_id INTEGER REFERENCES equipment(id), "
            "holder_user_id INTEGER REFERENCES users(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "permit_type TEXT NOT NULL, "
            "title TEXT NOT NULL, "
            "valid_from TEXT NOT NULL, "
            "valid_to TEXT NOT NULL, "
            "issued_on TEXT NOT NULL DEFAULT '', "
            "closed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE incident_actions ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "incident_id INTEGER NOT NULL REFERENCES incidents(id), "
            "owner_user_id INTEGER NOT NULL REFERENCES users(id), "
            "title TEXT NOT NULL, "
            "priority TEXT NOT NULL DEFAULT 'medium', "
            "due_on TEXT NOT NULL, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE TABLE risk_assessments ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "equipment_id INTEGER REFERENCES equipment(id), "
            "assessor_user_id INTEGER NOT NULL REFERENCES users(id), "
            "title TEXT NOT NULL, "
            "likelihood INTEGER NOT NULL DEFAULT 1, "
            "consequence INTEGER NOT NULL DEFAULT 1, "
            "risk_score INTEGER NOT NULL DEFAULT 0, "
            "band TEXT NOT NULL DEFAULT 'low', "
            "assessed_on TEXT NOT NULL, "
            "review_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_safety_permits_facility_status "
            "ON safety_permits (facility_id, status)",
            "CREATE INDEX idx_safety_permits_equipment "
            "ON safety_permits (equipment_id, permit_type, status)",
            "CREATE INDEX idx_incident_actions_incident ON incident_actions (incident_id, status)",
            "CREATE INDEX idx_incident_actions_due ON incident_actions (status, due_on)",
            "CREATE INDEX idx_risk_assessments_facility ON risk_assessments (facility_id, status)",
        ],
    ),
    (
        25,
        [
            "CREATE TABLE hazards ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "equipment_id INTEGER REFERENCES equipment(id), "
            "risk_assessment_id INTEGER REFERENCES risk_assessments(id), "
            "title TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'other', "
            "severity TEXT NOT NULL DEFAULT 'minor', "
            "identified_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'identified')",
            "CREATE TABLE ppe_issues ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "user_id INTEGER NOT NULL REFERENCES users(id), "
            "facility_id INTEGER REFERENCES facilities(id), "
            "item TEXT NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 1, "
            "unit_cost_cents INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "issued_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "returned_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'issued')",
            "CREATE TABLE lockout_tagouts ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            "applied_by_user_id INTEGER NOT NULL REFERENCES users(id), "
            "reason TEXT NOT NULL, "
            "applied_on TEXT NOT NULL, "
            "released_on TEXT NOT NULL DEFAULT '', "
            "released_by TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'applied')",
            "CREATE INDEX idx_hazards_facility_status ON hazards (facility_id, status)",
            "CREATE INDEX idx_hazards_equipment ON hazards (equipment_id)",
            "CREATE INDEX idx_ppe_issues_user ON ppe_issues (user_id, status)",
            "CREATE INDEX idx_ppe_issues_item ON ppe_issues (item, status)",
            "CREATE INDEX idx_lockout_tagouts_equipment ON lockout_tagouts (equipment_id, status)",
        ],
    ),
    (
        26,
        [
            "CREATE TABLE safety_inspections ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "equipment_id INTEGER REFERENCES equipment(id), "
            "inspector_user_id INTEGER NOT NULL REFERENCES users(id), "
            "inspection_type TEXT NOT NULL DEFAULT 'routine', "
            "scheduled_on TEXT NOT NULL, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "items_total INTEGER NOT NULL DEFAULT 0, "
            "items_passed INTEGER NOT NULL DEFAULT 0, "
            "score_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE TABLE safety_drills ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "drill_type TEXT NOT NULL DEFAULT 'fire', "
            "scheduled_on TEXT NOT NULL, "
            "conducted_on TEXT NOT NULL DEFAULT '', "
            "expected_participants INTEGER NOT NULL DEFAULT 0, "
            "participants INTEGER NOT NULL DEFAULT 0, "
            "compliance_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE TABLE safety_trainings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "user_id INTEGER NOT NULL REFERENCES users(id), "
            "course TEXT NOT NULL, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "score_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE INDEX idx_safety_inspections_facility "
            "ON safety_inspections (facility_id, status)",
            "CREATE INDEX idx_safety_inspections_scheduled "
            "ON safety_inspections (status, scheduled_on)",
            "CREATE INDEX idx_safety_drills_facility ON safety_drills (facility_id, status)",
            "CREATE INDEX idx_safety_drills_scheduled ON safety_drills (status, scheduled_on)",
            "CREATE INDEX idx_safety_trainings_user ON safety_trainings (user_id, status)",
            "CREATE INDEX idx_safety_trainings_expiry ON safety_trainings (status, expires_on)",
            "CREATE INDEX idx_safety_permits_validity "
            "ON safety_permits (status, valid_from, valid_to)",
            "CREATE INDEX idx_risk_assessments_review ON risk_assessments (status, review_on)",
        ],
    ),
)
