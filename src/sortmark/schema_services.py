"""Site services schema: cleaning, pest control, patrols, keys, uniforms.

Migration versions are global and append-only; the services slice
owns versions 39 to 41. A service schedule is a recurring facilities
obligation at one plant — cleaning rounds, pest-control visits,
internal waste-collection rounds, security patrols, inspections —
performed by a contractor party where one is engaged, or by site
staff where ``party_id`` is NULL. Each generated occurrence is a
service visit scored on tasks done against tasks due; a visit missed
past its grace earns a service credit against the visit fee. Patrol
coverage, key loans and uniform stock are exact integer counts, and
money is integer cents with scores in basis points throughout.
References are real foreign keys and optional links are nullable
rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

SERVICE_MIGRATIONS: tuple[Migration, ...] = (
    (
        39,
        [
            "CREATE TABLE service_schedules ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "kind TEXT NOT NULL DEFAULT 'cleaning', "
            "area TEXT NOT NULL, "
            "frequency_days INTEGER NOT NULL DEFAULT 7, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL DEFAULT '', "
            "next_due_on TEXT NOT NULL, "
            "grace_days INTEGER NOT NULL DEFAULT 0, "
            "tasks_per_visit INTEGER NOT NULL DEFAULT 1, "
            "visit_fee_cents INTEGER NOT NULL DEFAULT 0, "
            "credit_rate_bp INTEGER NOT NULL DEFAULT 0, "
            "credit_per_day_bp INTEGER NOT NULL DEFAULT 0, "
            "late_penalty_bp_per_day INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE service_visits ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "schedule_id INTEGER NOT NULL REFERENCES service_schedules(id), "
            "due_on TEXT NOT NULL, "
            "visited_on TEXT NOT NULL DEFAULT '', "
            "tasks_total INTEGER NOT NULL DEFAULT 0, "
            "tasks_done INTEGER NOT NULL DEFAULT 0, "
            "collected_kg INTEGER NOT NULL DEFAULT 0, "
            "score_bp INTEGER NOT NULL DEFAULT 0, "
            "credit_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE INDEX idx_service_schedules_facility "
            "ON service_schedules (facility_id, status)",
            "CREATE INDEX idx_service_schedules_due "
            "ON service_schedules (status, next_due_on)",
            "CREATE INDEX idx_service_schedules_party ON service_schedules (party_id)",
            "CREATE INDEX idx_service_visits_schedule "
            "ON service_visits (schedule_id, status)",
            "CREATE INDEX idx_service_visits_due ON service_visits (status, due_on)",
        ],
    ),
