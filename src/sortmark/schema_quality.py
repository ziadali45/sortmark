"""Quality, maintenance and invoicing schema."""

from sortmark.store import (
    AMOUNT_CENTS_COLUMN,
    CODE_COLUMN,
    CONTAMINATION_BP_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    MATERIAL_ID_COLUMN,
    MOISTURE_BP_COLUMN,
    OPEN_STATUS,
    PARTY_ID_COLUMN,
    RECORDED_STATUS,
    TITLE_COLUMN,
    TOTAL_CENTS_COLUMN,
    Migration,
)

QUALITY_MIGRATIONS: tuple[Migration, ...] = (
    (
        6,
        [
            "CREATE TABLE quality_samples ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "sample_kg INTEGER NOT NULL, "
            + CONTAMINATION_BP_COLUMN
            + MOISTURE_BP_COLUMN
            + "sampled_on TEXT NOT NULL, "
            + RECORDED_STATUS,
            "CREATE TABLE work_orders ("
            + ID_COLUMN
            + CODE_COLUMN
            + "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            + TITLE_COLUMN
            + "priority TEXT NOT NULL DEFAULT 'normal', "
            "opened_on TEXT NOT NULL, "
            "closed_on TEXT NOT NULL DEFAULT '', " + OPEN_STATUS,
            "CREATE TABLE invoices ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + "shipment_id INTEGER REFERENCES shipments(id), "
            + AMOUNT_CENTS_COLUMN
            + "tax_bp INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + ISSUED_ON_COLUMN
            + DRAFT_STATUS,
        ],
    ),
)
