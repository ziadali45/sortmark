"""Warehouse schema: bays, stockpiles, counts, holds, slots.

Migration versions are global and append-only; warehouse owns 51
to 53. Weights are integer kilograms, volumes tenths of a cubic
metre and variances signed kilograms/cents so a short count is
negative rather than clamped. Optional bay links on movements
mean material entering or leaving the yard.
"""

from __future__ import annotations

from sortmark.store import CODE_COLUMN, FACILITY_ID_COLUMN, ID_COLUMN, Migration

WAREHOUSE_MIGRATIONS: tuple[Migration, ...] = (
    (
        51,
        [
            "CREATE TABLE storage_bays ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "material_id INTEGER REFERENCES materials(id), "
            "label TEXT NOT NULL, "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "current_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE stockpiles ("
            + ID_COLUMN
            + CODE_COLUMN
            + "bay_id INTEGER NOT NULL REFERENCES storage_bays(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "formed_on TEXT NOT NULL, "
            "volume_m3_x10 INTEGER NOT NULL DEFAULT 0, "
            "density_kg_per_m3 INTEGER NOT NULL DEFAULT 500, "
            "estimated_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'building')",
            "CREATE TABLE stockpile_surveys ("
            + ID_COLUMN
            + CODE_COLUMN
            + "stockpile_id INTEGER NOT NULL REFERENCES stockpiles(id), "
            "surveyed_on TEXT NOT NULL, "
            "surveyor TEXT NOT NULL, "
            "volume_m3_x10 INTEGER NOT NULL DEFAULT 0, "
            "density_kg_per_m3 INTEGER NOT NULL DEFAULT 500, "
            "estimated_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_storage_bays_facility ON storage_bays (facility_id, status)",
            "CREATE INDEX idx_stockpiles_bay ON stockpiles (bay_id, status)",
            "CREATE INDEX idx_stockpile_surveys_pile ON stockpile_surveys (stockpile_id)",
        ],
    ),
    (
        52,
        [
            "CREATE TABLE inventory_counts ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "counted_on TEXT NOT NULL, "
            "counter TEXT NOT NULL, "
            "book_kg INTEGER NOT NULL DEFAULT 0, "
            "counted_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE count_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "count_id INTEGER NOT NULL REFERENCES inventory_counts(id), "
            "bay_id INTEGER NOT NULL REFERENCES storage_bays(id), "
            "book_kg INTEGER NOT NULL DEFAULT 0, "
            "counted_kg INTEGER NOT NULL DEFAULT 0, "
            "variance_kg INTEGER NOT NULL DEFAULT 0, "
            "unit_value_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "variance_cents INTEGER NOT NULL DEFAULT 0)",
            "CREATE TABLE quarantine_holds ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bay_id INTEGER REFERENCES storage_bays(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "reason TEXT NOT NULL DEFAULT 'contamination', "
            "held_on TEXT NOT NULL, "
            "released_on TEXT NOT NULL DEFAULT '', "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "held_by TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'held')",
            "CREATE INDEX idx_inventory_counts_facility ON inventory_counts (facility_id, status)",
            "CREATE INDEX idx_count_lines_count ON count_lines (count_id)",
            "CREATE INDEX idx_quarantine_holds_status ON quarantine_holds (status, held_on)",
        ],
    ),
    (
        53,
        [
            "CREATE TABLE bay_movements ("
            + ID_COLUMN
            + CODE_COLUMN
            + "from_bay_id INTEGER REFERENCES storage_bays(id), "
            "to_bay_id INTEGER REFERENCES storage_bays(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "moved_on TEXT NOT NULL, "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "moved_by TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE loading_slots ("
            + ID_COLUMN
            + CODE_COLUMN
            + "bay_id INTEGER NOT NULL REFERENCES storage_bays(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "slot_on TEXT NOT NULL, "
            "start_minute INTEGER NOT NULL, "
            "duration_minutes INTEGER NOT NULL DEFAULT 60, "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "booked_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_bay_movements_from ON bay_movements (from_bay_id, moved_on)",
            "CREATE INDEX idx_bay_movements_to ON bay_movements (to_bay_id, moved_on)",
            "CREATE INDEX idx_loading_slots_day ON loading_slots (slot_on, status)",
        ],
    ),
)
