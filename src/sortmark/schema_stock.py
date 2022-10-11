"""Stock movements, line runs and supply contracts schema."""

from __future__ import annotations

from sortmark.store import Migration

STOCK_MIGRATIONS: tuple[Migration, ...] = (
    (
        7,
        [
            "CREATE TABLE stock_movements ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "kind TEXT NOT NULL, "
            "kg INTEGER NOT NULL, "
            "moved_on TEXT NOT NULL, "
            "note TEXT NOT NULL DEFAULT '')",
            "CREATE TABLE line_runs ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "shift_date TEXT NOT NULL, "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "output_kg INTEGER NOT NULL DEFAULT 0, "
            "residue_kg INTEGER NOT NULL DEFAULT 0, "
            "downtime_minutes INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE contracts ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "min_kg_per_month INTEGER NOT NULL DEFAULT 0, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
        ],
    ),
)
