"""Collections schema: rounds, stops, containers, crews, points.

Migration versions are global and append-only; collections owns
60 to 62. Weights are integer kilograms and crew time whole
minutes, matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import CODE_COLUMN, FACILITY_ID_COLUMN, ID_COLUMN, Migration

COLLECTIONS_MIGRATIONS: tuple[Migration, ...] = (
    (
        60,
        [
            "CREATE TABLE collection_rounds ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "round_on TEXT NOT NULL, "
            "vehicle_id INTEGER REFERENCES vehicles(id), "
            "driver TEXT NOT NULL, "
            "planned_stops INTEGER NOT NULL DEFAULT 0, "
            "completed_stops INTEGER NOT NULL DEFAULT 0, "
            "planned_kg INTEGER NOT NULL DEFAULT 0, "
            "collected_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE collection_stops ("
            + ID_COLUMN
            + CODE_COLUMN
            + "round_id INTEGER NOT NULL REFERENCES collection_rounds(id), "
            "customer TEXT NOT NULL, "
            "address TEXT NOT NULL, "
            "sequence INTEGER NOT NULL DEFAULT 1, "
            "expected_kg INTEGER NOT NULL DEFAULT 0, "
            "collected_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE TABLE container_assets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "party_id INTEGER REFERENCES parties(id), "
            "kind TEXT NOT NULL DEFAULT 'skip', "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "current_kg INTEGER NOT NULL DEFAULT 0, "
            "location TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE INDEX idx_collection_rounds_day ON collection_rounds (round_on, status)",
            "CREATE INDEX idx_collection_stops_round ON collection_stops (round_id, status)",
            "CREATE INDEX idx_container_assets_facility ON container_assets (facility_id, status)",
        ],
    ),
    (
        61,
        [
            "CREATE TABLE container_deliveries ("
            + ID_COLUMN
            + CODE_COLUMN
            + "container_id INTEGER NOT NULL REFERENCES container_assets(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "delivered_on TEXT NOT NULL, "
            "action TEXT NOT NULL DEFAULT 'deliver', "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE TABLE missed_collections ("
            + ID_COLUMN
            + CODE_COLUMN
            + "stop_id INTEGER REFERENCES collection_stops(id), "
            "round_id INTEGER REFERENCES collection_rounds(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "reported_on TEXT NOT NULL, "
            "reason TEXT NOT NULL DEFAULT 'blocked', "
            "rescheduled_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'reported')",
            "CREATE TABLE collection_crews ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "round_id INTEGER REFERENCES collection_rounds(id), "
            "member TEXT NOT NULL, "
            "role TEXT NOT NULL DEFAULT 'loader', "
            "shift_on TEXT NOT NULL, "
            "minutes_worked INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'rostered')",
            "CREATE INDEX idx_container_deliveries_day ON container_deliveries (delivered_on)",
            "CREATE INDEX idx_missed_collections_party ON missed_collections (party_id, status)",
            "CREATE INDEX idx_collection_crews_day ON collection_crews (shift_on, status)",
        ],
    ),
    (
        62,
        [
            "CREATE TABLE round_weighings ("
            + ID_COLUMN
            + CODE_COLUMN
            + "round_id INTEGER NOT NULL REFERENCES collection_rounds(id), "
            "weighed_on TEXT NOT NULL, "
            "gross_kg INTEGER NOT NULL DEFAULT 0, "
            "tare_kg INTEGER NOT NULL DEFAULT 0, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE service_points ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "label TEXT NOT NULL, "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "containers INTEGER NOT NULL DEFAULT 1, "
            "frequency_days INTEGER NOT NULL DEFAULT 7, "
            "last_collected_on TEXT NOT NULL DEFAULT '', "
            "next_due_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE INDEX idx_round_weighings_round ON round_weighings (round_id)",
            "CREATE INDEX idx_service_points_due ON service_points (next_due_on, status)",
        ],
    ),
)
