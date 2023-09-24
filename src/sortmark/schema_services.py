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
    (
        40,
        [
            "CREATE TABLE security_patrols ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "route TEXT NOT NULL, "
            "patrolled_on TEXT NOT NULL, "
            "checkpoints_total INTEGER NOT NULL DEFAULT 0, "
            "checkpoints_hit INTEGER NOT NULL DEFAULT 0, "
            "coverage_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE site_keys ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "label TEXT NOT NULL, "
            "copies_total INTEGER NOT NULL DEFAULT 1, "
            "copies_out INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE key_loans ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "key_id INTEGER NOT NULL REFERENCES site_keys(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "holder_name TEXT NOT NULL, "
            "loaned_on TEXT NOT NULL, "
            "due_back_on TEXT NOT NULL, "
            "returned_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'out')",
            "CREATE INDEX idx_security_patrols_facility "
            "ON security_patrols (facility_id, patrolled_on)",
            "CREATE INDEX idx_security_patrols_party ON security_patrols (party_id)",
            "CREATE INDEX idx_site_keys_facility ON site_keys (facility_id, status)",
            "CREATE INDEX idx_key_loans_key ON key_loans (key_id, status)",
            "CREATE INDEX idx_key_loans_due ON key_loans (status, due_back_on)",
            "CREATE INDEX idx_key_loans_party ON key_loans (party_id)",
        ],
    ),
    (
        41,
        [
            "CREATE TABLE uniform_items ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "garment TEXT NOT NULL, "
            "size TEXT NOT NULL, "
            "stock_on_hand INTEGER NOT NULL DEFAULT 0, "
            "reorder_level INTEGER NOT NULL DEFAULT 0, "
            "unit_cost_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE uniform_issues ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "item_id INTEGER NOT NULL REFERENCES uniform_items(id), "
            "holder_name TEXT NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 1, "
            "returned_quantity INTEGER NOT NULL DEFAULT 0, "
            "issued_on TEXT NOT NULL, "
            "returned_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'issued')",
            "CREATE TABLE facility_inspections ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "schedule_id INTEGER REFERENCES service_schedules(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "area TEXT NOT NULL, "
            "inspected_on TEXT NOT NULL, "
            "checks_total INTEGER NOT NULL DEFAULT 0, "
            "checks_passed INTEGER NOT NULL DEFAULT 0, "
            "score_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE INDEX idx_uniform_items_facility "
            "ON uniform_items (facility_id, status)",
            "CREATE INDEX idx_uniform_issues_item ON uniform_issues (item_id, status)",
            "CREATE INDEX idx_facility_inspections_facility "
            "ON facility_inspections (facility_id, inspected_on)",
            "CREATE INDEX idx_facility_inspections_schedule "
            "ON facility_inspections (schedule_id)",
            "CREATE INDEX idx_facility_inspections_party "
            "ON facility_inspections (party_id)",
        ],
    ),
)
