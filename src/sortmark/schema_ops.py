"""Operations schema: loads, bales, shipments, equipment, incidents."""

from __future__ import annotations

from sortmark.store import Migration

OPS_MIGRATIONS: tuple[Migration, ...] = (
    (
        4,
        [
            "CREATE TABLE inbound_loads ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "gross_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL, "
            "net_kg INTEGER NOT NULL, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "arrived_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE TABLE bales ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "line_id INTEGER REFERENCES sorting_lines(id), "
            "weight_kg INTEGER NOT NULL, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "grade TEXT NOT NULL DEFAULT 'ungraded', "
            "produced_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'stored')",
        ],
    ),
    (
        5,
        [
            "CREATE TABLE shipments ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "bale_count INTEGER NOT NULL DEFAULT 0, "
            "total_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "shipped_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE equipment ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "name TEXT NOT NULL, "
            "kind TEXT NOT NULL, "
            "installed_on TEXT NOT NULL, "
            "service_interval_days INTEGER NOT NULL DEFAULT 90, "
            "last_service_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'operational')",
            "CREATE TABLE incidents ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "title TEXT NOT NULL, "
            "severity TEXT NOT NULL DEFAULT 'minor', "
            "reported_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'open')",
        ],
    ),
)
