"""Glass cullet schema: sources, lots, bunkers, sort runs.

Migration versions are global and append-only; glass cullet
processing owns 81 to 83. Weights are integer kilograms, money
integer cents, shares integer basis points, matching the entity
specs. Colour mix shares on a lot are basis points of its net
weight and must sum to a whole lot.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    PERIOD_START_COLUMN,
    RECORDED_STATUS,
    Migration,
)

GLASS_MIGRATIONS: tuple[Migration, ...] = (
    (
        81,
        [
            "CREATE TABLE cullet_sources ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'kerbside', "
            "colour TEXT NOT NULL DEFAULT 'mixed', "
            "expected_kg_per_day INTEGER NOT NULL DEFAULT 0, "
            "contamination_limit_bp INTEGER NOT NULL DEFAULT 500, "
            "purchase_cents_per_tonne INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE cullet_lots ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER NOT NULL REFERENCES cullet_sources(id), "
            "received_on TEXT NOT NULL, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "processed_kg INTEGER NOT NULL DEFAULT 0, "
            "clear_bp INTEGER NOT NULL DEFAULT 0, "
            "green_bp INTEGER NOT NULL DEFAULT 0, "
            "amber_bp INTEGER NOT NULL DEFAULT 0, "
            "other_bp INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE TABLE cullet_bunkers ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "colour TEXT NOT NULL DEFAULT 'mixed', "
            "capacity_kg INTEGER NOT NULL DEFAULT 200000, "
            "stock_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_cullet_sources_facility ON cullet_sources (facility_id, status)",
            "CREATE INDEX idx_cullet_lots_facility ON cullet_lots (facility_id, received_on)",
            "CREATE INDEX idx_cullet_lots_source ON cullet_lots (source_id, status)",
            "CREATE INDEX idx_cullet_bunkers_facility ON cullet_bunkers (facility_id, colour)",
        ],
    ),
    (
        82,
        [
            "CREATE TABLE colour_sort_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER NOT NULL REFERENCES cullet_lots(id), "
            "bunker_id INTEGER NOT NULL REFERENCES cullet_bunkers(id), "
            "run_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "target_colour TEXT NOT NULL DEFAULT 'clear', "
            "input_kg INTEGER NOT NULL DEFAULT 0, "
            "accepted_kg INTEGER NOT NULL DEFAULT 0, "
            "reject_kg INTEGER NOT NULL DEFAULT 0, "
            "fines_kg INTEGER NOT NULL DEFAULT 0, "
            "purity_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'completed')",
            "CREATE TABLE cullet_checks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "lot_id INTEGER REFERENCES cullet_lots(id), "
            "bunker_id INTEGER REFERENCES cullet_bunkers(id), "
            "checked_on TEXT NOT NULL, "
            "checker TEXT NOT NULL, "
            "grade TEXT NOT NULL DEFAULT 'mixed_melt', "
            "ceramic_bp INTEGER NOT NULL DEFAULT 0, "
            "metal_bp INTEGER NOT NULL DEFAULT 0, "
            "organic_bp INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE furnace_feed_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bunker_id INTEGER NOT NULL REFERENCES cullet_bunkers(id), "
            "fed_on TEXT NOT NULL, "
            "grade TEXT NOT NULL DEFAULT 'mixed_melt', "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "cullet_share_bp INTEGER NOT NULL DEFAULT 10000, "
            "status TEXT NOT NULL DEFAULT 'fed')",
            "CREATE INDEX idx_colour_sort_runs_lot ON colour_sort_runs (lot_id, run_on)",
            "CREATE INDEX idx_colour_sort_runs_bunker ON colour_sort_runs (bunker_id, run_on)",
            "CREATE INDEX idx_cullet_checks_lot ON cullet_checks (lot_id, checked_on)",
            "CREATE INDEX idx_furnace_feed_bunker ON furnace_feed_batches (bunker_id, fed_on)",
        ],
    ),
    (
        83,
        [
            "CREATE TABLE cullet_shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bunker_id INTEGER NOT NULL REFERENCES cullet_bunkers(id), "
            "buyer TEXT NOT NULL, "
            "grade TEXT NOT NULL DEFAULT 'mixed_melt', "
            "shipped_on TEXT NOT NULL, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "gross_cents INTEGER NOT NULL DEFAULT 0, "
            "deduction_cents INTEGER NOT NULL DEFAULT 0, "
            "haul_cents INTEGER NOT NULL DEFAULT 0, "
            "net_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'dispatched')",
            "CREATE TABLE glass_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PERIOD_START_COLUMN
            + "period_days INTEGER NOT NULL DEFAULT 30, "
            "target_bp INTEGER NOT NULL DEFAULT 0, "
            "inbound_kg INTEGER NOT NULL DEFAULT 0, "
            "recovered_kg INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE INDEX idx_cullet_shipments_facility "
            "ON cullet_shipments (facility_id, shipped_on)",
            "CREATE INDEX idx_cullet_shipments_bunker ON cullet_shipments (bunker_id, status)",
            "CREATE INDEX idx_glass_targets_facility ON glass_targets (facility_id, period_start)",
        ],
    ),
)
