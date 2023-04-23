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
            "CREATE INDEX idx_incident_actions_incident "
            "ON incident_actions (incident_id, status)",
            "CREATE INDEX idx_incident_actions_due "
            "ON incident_actions (status, due_on)",
            "CREATE INDEX idx_risk_assessments_facility "
            "ON risk_assessments (facility_id, status)",
        ],
    ),
)
