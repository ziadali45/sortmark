"""Packaging schema: items, batches, usage, pools, labels, counts.

Migration versions are global and append-only; packaging owns
57 to 59. Quantities are whole units of each item's measure and
money integer cents, matching the entity specs.
"""

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    LABEL_COLUMN,
    MATERIAL_ID_COLUMN,
    OPEN_STATUS,
    OPTIONAL_MATERIAL_ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PARTY_ID_COLUMN,
    PLANNED_STATUS,
    RECEIVED_ON_COLUMN,
    RECORDED_STATUS,
    UNIT_COST_CENTS_COLUMN,
    Migration,
)

PACKAGING_MIGRATIONS: tuple[Migration, ...] = (
    (
        57,
        [
            "CREATE TABLE packaging_items ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'film', "
            "unit TEXT NOT NULL DEFAULT 'roll', "
            "on_hand INTEGER NOT NULL DEFAULT 0, "
            "reorder_level INTEGER NOT NULL DEFAULT 0, " + UNIT_COST_CENTS_COLUMN + ACTIVE_STATUS,
            "CREATE TABLE packaging_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + "item_id INTEGER NOT NULL REFERENCES packaging_items(id), "
            + OPTIONAL_PARTY_ID_COLUMN
            + RECEIVED_ON_COLUMN
            + "quantity INTEGER NOT NULL DEFAULT 0, "
            "quantity_remaining INTEGER NOT NULL DEFAULT 0, "
            + UNIT_COST_CENTS_COLUMN
            + "expires_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE TABLE packaging_usages ("
            + ID_COLUMN
            + CODE_COLUMN
            + "item_id INTEGER NOT NULL REFERENCES packaging_items(id), "
            + OPTIONAL_MATERIAL_ID_COLUMN
            + "used_on TEXT NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 0, "
            "bales_produced INTEGER NOT NULL DEFAULT 0, "
            "waste_quantity INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_packaging_items_facility ON packaging_items (facility_id, status)",
            "CREATE INDEX idx_packaging_batches_item ON packaging_batches (item_id, status)",
            "CREATE INDEX idx_packaging_usages_item ON packaging_usages (item_id, used_on)",
        ],
    ),
    (
        58,
        [
            "CREATE TABLE pallet_pools ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + LABEL_COLUMN
            + "on_hand INTEGER NOT NULL DEFAULT 0, "
            "damaged INTEGER NOT NULL DEFAULT 0, "
            "deposit_cents INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE label_batches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "printed_on TEXT NOT NULL, "
            "labels_printed INTEGER NOT NULL DEFAULT 0, "
            "labels_used INTEGER NOT NULL DEFAULT 0, "
            "labels_void INTEGER NOT NULL DEFAULT 0, " + OPEN_STATUS,
            "CREATE TABLE wrap_checks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "bale_id INTEGER REFERENCES bales(id), "
            "checked_on TEXT NOT NULL, "
            "checker TEXT NOT NULL, "
            "layers INTEGER NOT NULL DEFAULT 0, "
            "required_layers INTEGER NOT NULL DEFAULT 0, "
            "tension_bp INTEGER NOT NULL DEFAULT 0, "
            "result TEXT NOT NULL DEFAULT 'pass', " + RECORDED_STATUS,
            "CREATE INDEX idx_pallet_pools_facility ON pallet_pools (facility_id, status)",
            "CREATE INDEX idx_label_batches_material ON label_batches (material_id, status)",
            "CREATE INDEX idx_wrap_checks_facility ON wrap_checks (facility_id, checked_on)",
        ],
    ),
    (
        59,
        [
            "CREATE TABLE packaging_counts ("
            + ID_COLUMN
            + CODE_COLUMN
            + "item_id INTEGER NOT NULL REFERENCES packaging_items(id), "
            "counted_on TEXT NOT NULL, "
            "counter TEXT NOT NULL, "
            "book_quantity INTEGER NOT NULL DEFAULT 0, "
            "counted_quantity INTEGER NOT NULL DEFAULT 0, "
            "variance INTEGER NOT NULL DEFAULT 0, " + PLANNED_STATUS,
            "CREATE TABLE supplier_returns ("
            + ID_COLUMN
            + CODE_COLUMN
            + "item_id INTEGER NOT NULL REFERENCES packaging_items(id), "
            + PARTY_ID_COLUMN
            + "returned_on TEXT NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 0, "
            "credit_cents INTEGER NOT NULL DEFAULT 0, "
            "reason TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'raised')",
            "CREATE INDEX idx_packaging_counts_item ON packaging_counts (item_id, status)",
            "CREATE INDEX idx_supplier_returns_party ON supplier_returns (party_id, status)",
        ],
    ),
)
