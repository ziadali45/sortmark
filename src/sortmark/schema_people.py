"""People, access, shifts and gate schema (migrations 8 and 9).

Version 8 adds roles, users, their role assignments and rostered
shifts. Version 9 adds gate passes, vehicles, visitors and the
append-only gate movement log written on every vehicle check-in/out.
Role permissions are stored as data (a comma-separated list on the
role row) so access rules change without code changes.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    NAME_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    SCHEDULED_STATUS,
    Migration,
)

PEOPLE_MIGRATIONS: tuple[Migration, ...] = (
    (
        8,
        [
            "CREATE TABLE roles ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "description TEXT NOT NULL DEFAULT '', "
            "permissions TEXT NOT NULL DEFAULT '', " + ACTIVE_STATUS,
            "CREATE TABLE users ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "email TEXT NOT NULL, "
            + FACILITY_ID_COLUMN
            + "job_title TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'invited')",
            "CREATE TABLE user_roles ("
            + ID_COLUMN
            + "user_id INTEGER NOT NULL REFERENCES users(id), "
            "role_id INTEGER NOT NULL REFERENCES roles(id), "
            "assigned_on TEXT NOT NULL, "
            "assigned_by TEXT NOT NULL DEFAULT '', "
            "revoked_on TEXT NOT NULL DEFAULT '')",
            "CREATE INDEX user_roles_user_idx ON user_roles (user_id, revoked_on)",
            "CREATE TABLE shifts ("
            + ID_COLUMN
            + CODE_COLUMN
            + "user_id INTEGER NOT NULL REFERENCES users(id), "
            + FACILITY_ID_COLUMN
            + "line_id INTEGER REFERENCES sorting_lines(id), "
            "shift_date TEXT NOT NULL, "
            "start_minute INTEGER NOT NULL, "
            "end_minute INTEGER NOT NULL, "
            "break_minutes INTEGER NOT NULL DEFAULT 0, "
            "kind TEXT NOT NULL DEFAULT 'early', " + SCHEDULED_STATUS,
            "CREATE INDEX shifts_user_date_idx ON shifts (user_id, shift_date)",
            "CREATE INDEX shifts_line_date_idx ON shifts (line_id, shift_date)",
        ],
    ),
    (
        9,
        [
            "CREATE TABLE gate_passes ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "user_id INTEGER REFERENCES users(id), "
            "holder_name TEXT NOT NULL, "
            "purpose TEXT NOT NULL, "
            "valid_from TEXT NOT NULL, "
            "valid_to TEXT NOT NULL, " + DRAFT_STATUS,
            "CREATE INDEX gate_passes_status_idx ON gate_passes (status, valid_to)",
            "CREATE TABLE vehicles ("
            + ID_COLUMN
            + CODE_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "facility_id INTEGER REFERENCES facilities(id), "
            "kind TEXT NOT NULL, "
            "capacity_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL DEFAULT 0, "
            "last_gross_kg INTEGER NOT NULL DEFAULT 0, "
            "last_payload_kg INTEGER NOT NULL DEFAULT 0, "
            "checked_in_at TEXT NOT NULL DEFAULT '', "
            "checked_out_at TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'off_site')",
            "CREATE TABLE visitors ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "host_user_id INTEGER NOT NULL REFERENCES users(id), "
            + NAME_COLUMN
            + "company TEXT NOT NULL DEFAULT '', "
            "purpose TEXT NOT NULL DEFAULT '', "
            "signed_in_at TEXT NOT NULL DEFAULT '', "
            "signed_out_at TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'expected')",
            "CREATE INDEX visitors_status_idx ON visitors (status, signed_in_at)",
            "CREATE TABLE gate_movements ("
            + ID_COLUMN
            + FACILITY_ID_COLUMN
            + "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "pass_id INTEGER REFERENCES gate_passes(id), "
            "direction TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL, "
            "payload_kg INTEGER NOT NULL, "
            "moved_at TEXT NOT NULL)",
            "CREATE INDEX gate_movements_idx ON gate_movements (facility_id, moved_at)",
        ],
    ),
)
