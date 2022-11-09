"""People, access, shifts and gate schema (migrations 8 and 9).

Version 8 adds roles, users, their role assignments and rostered
shifts. Version 9 adds gate passes, vehicles, visitors and the
append-only gate movement log written on every vehicle check-in/out.
Role permissions are stored as data (a comma-separated list on the
role row) so access rules change without code changes.
"""

from __future__ import annotations

from sortmark.store import Migration

PEOPLE_MIGRATIONS: tuple[Migration, ...] = (
    (
        8,
        [
            "CREATE TABLE roles ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "description TEXT NOT NULL DEFAULT '', "
            "permissions TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE users ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "email TEXT NOT NULL, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "job_title TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'invited')",
            "CREATE TABLE user_roles ("
            "id INTEGER PRIMARY KEY, "
            "user_id INTEGER NOT NULL REFERENCES users(id), "
            "role_id INTEGER NOT NULL REFERENCES roles(id), "
            "assigned_on TEXT NOT NULL, "
            "assigned_by TEXT NOT NULL DEFAULT '', "
            "revoked_on TEXT NOT NULL DEFAULT '')",
            "CREATE INDEX user_roles_user_idx ON user_roles (user_id, revoked_on)",
            "CREATE TABLE shifts ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "user_id INTEGER NOT NULL REFERENCES users(id), "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "line_id INTEGER REFERENCES sorting_lines(id), "
            "shift_date TEXT NOT NULL, "
            "start_minute INTEGER NOT NULL, "
            "end_minute INTEGER NOT NULL, "
            "break_minutes INTEGER NOT NULL DEFAULT 0, "
            "kind TEXT NOT NULL DEFAULT 'early', "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE INDEX shifts_user_date_idx ON shifts (user_id, shift_date)",
            "CREATE INDEX shifts_line_date_idx ON shifts (line_id, shift_date)",
        ],
    ),
    (
        9,
        [
            "CREATE TABLE gate_passes ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "user_id INTEGER REFERENCES users(id), "
            "holder_name TEXT NOT NULL, "
            "purpose TEXT NOT NULL, "
            "valid_from TEXT NOT NULL, "
            "valid_to TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX gate_passes_status_idx ON gate_passes (status, valid_to)",
            "CREATE TABLE vehicles ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER REFERENCES parties(id), "
            "facility_id INTEGER REFERENCES facilities(id), "
            "kind TEXT NOT NULL, "
            "capacity_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL DEFAULT 0, "
            "last_gross_kg INTEGER NOT NULL DEFAULT 0, "
            "last_payload_kg INTEGER NOT NULL DEFAULT 0, "
            "checked_in_at TEXT NOT NULL DEFAULT '', "
            "checked_out_at TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'off_site')",
            "CREATE TABLE visitors ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "host_user_id INTEGER NOT NULL REFERENCES users(id), "
            "name TEXT NOT NULL, "
            "company TEXT NOT NULL DEFAULT '', "
            "purpose TEXT NOT NULL DEFAULT '', "
            "signed_in_at TEXT NOT NULL DEFAULT '', "
            "signed_out_at TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'expected')",
            "CREATE INDEX visitors_status_idx ON visitors (status, signed_in_at)",
            "CREATE TABLE gate_movements ("
            "id INTEGER PRIMARY KEY, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "pass_id INTEGER REFERENCES gate_passes(id), "
            "direction TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL, "
            "payload_kg INTEGER NOT NULL, "
            "moved_at TEXT NOT NULL)",
            "CREATE INDEX gate_movements_idx ON gate_movements (facility_id, moved_at)",
        ],
    ),
)
