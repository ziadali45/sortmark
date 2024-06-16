"""Core schema: facilities, materials, parties.

Migration versions are global and append-only. Version 1 is the
audit log; domain migrations start at 2.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    NAME_COLUMN,
    Migration,
)

CORE_MIGRATIONS: tuple[Migration, ...] = (
    (
        2,
        [
            "CREATE TABLE facilities ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "city TEXT NOT NULL, "
            "permit_ref TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active', "
            "created_at TEXT NOT NULL DEFAULT (datetime('now')))",
            "CREATE TABLE materials ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "category TEXT NOT NULL, "
            "target_contamination_bp INTEGER NOT NULL DEFAULT 500, "
            "reject_contamination_bp INTEGER NOT NULL DEFAULT 2500, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
        ],
    ),
    (
        3,
        [
            "CREATE TABLE parties ("
            + ID_COLUMN
            + CODE_COLUMN
            + NAME_COLUMN
            + "kind TEXT NOT NULL, "
            "contact_email TEXT NOT NULL DEFAULT '', " + ACTIVE_STATUS,
            "CREATE TABLE sorting_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + NAME_COLUMN
            + "capacity_kg_per_hour INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'running')",
        ],
    ),
)
