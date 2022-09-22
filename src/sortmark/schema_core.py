"""Core schema: facilities, materials, parties.

Migration versions are global and append-only. Version 1 is the
audit log; domain migrations start at 2.
"""

from __future__ import annotations

from sortmark.store import Migration

CORE_MIGRATIONS: tuple[Migration, ...] = (
    (
        2,
        [
            "CREATE TABLE facilities ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "city TEXT NOT NULL, "
            "permit_ref TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active', "
            "created_at TEXT NOT NULL DEFAULT (datetime('now')))",
            "CREATE TABLE materials ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "category TEXT NOT NULL, "
            "target_contamination_bp INTEGER NOT NULL DEFAULT 500, "
            "reject_contamination_bp INTEGER NOT NULL DEFAULT 2500, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
        ],
    ),
    (
        3,
        [
            "CREATE TABLE parties ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "kind TEXT NOT NULL, "
            "contact_email TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE sorting_lines ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "name TEXT NOT NULL, "
            "capacity_kg_per_hour INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'running')",
        ],
    ),
)
