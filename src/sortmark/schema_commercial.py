"""Commercial schema: price indexes, settlements and payments.

Migration versions are global and append-only; the commercial slice
owns versions 12 to 14. Money is integer cents, weights integer
kilograms and percentages integer basis points throughout, matching
the rest of the schema. References are real foreign keys so a
settlement can never point at a party or shipment that does not
exist, and optional links (a payment not yet allocated to an
invoice) are nullable rather than sentinel ids.
"""

from sortmark.store import (
    AMOUNT_CENTS_COLUMN,
    CODE_COLUMN,
    DRAFT_STATUS,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    MATERIAL_ID_COLUMN,
    PARTY_ID_COLUMN,
    PERIOD_END_COLUMN,
    PERIOD_START_COLUMN,
    PROPOSED_STATUS,
    RECEIVED_ON_COLUMN,
    RECEIVED_STATUS,
    Migration,
)

COMMERCIAL_MIGRATIONS: tuple[Migration, ...] = (
    (
        12,
        [
            "CREATE TABLE price_indexes ("
            + ID_COLUMN
            + CODE_COLUMN
            + MATERIAL_ID_COLUMN
            + "index_name TEXT NOT NULL, "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "index_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "movement_bp INTEGER NOT NULL DEFAULT 0, "
            "source TEXT NOT NULL DEFAULT '', " + DRAFT_STATUS,
            "CREATE TABLE settlements ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "shipment_id INTEGER REFERENCES shipments(id), "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "total_kg INTEGER NOT NULL DEFAULT 0, "
            "gross_cents INTEGER NOT NULL DEFAULT 0, "
            "deductions_cents INTEGER NOT NULL DEFAULT 0, "
            "rebate_cents INTEGER NOT NULL DEFAULT 0, "
            "net_cents INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE TABLE payments ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + "invoice_id INTEGER REFERENCES invoices(id), "
            "settlement_id INTEGER REFERENCES settlements(id), "
            + AMOUNT_CENTS_COLUMN
            + "allocated_cents INTEGER NOT NULL DEFAULT 0, "
            "method TEXT NOT NULL DEFAULT 'bank_transfer', "
            + RECEIVED_ON_COLUMN
            + "reference TEXT NOT NULL DEFAULT '', "
            + RECEIVED_STATUS,
            "CREATE INDEX idx_price_indexes_material_period "
            "ON price_indexes (material_id, period_start)",
            "CREATE INDEX idx_settlements_party_period ON settlements (party_id, period_start)",
            "CREATE INDEX idx_payments_party_received ON payments (party_id, received_on)",
            "CREATE INDEX idx_payments_invoice ON payments (invoice_id)",
        ],
    ),
    (
        13,
        [
            "CREATE TABLE credit_notes ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + "invoice_id INTEGER REFERENCES invoices(id), "
            + AMOUNT_CENTS_COLUMN
            + "applied_cents INTEGER NOT NULL DEFAULT 0, "
            "reason TEXT NOT NULL DEFAULT 'other', "
            + ISSUED_ON_COLUMN
            + "note TEXT NOT NULL DEFAULT '', "
            + DRAFT_STATUS,
            "CREATE TABLE rebates ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "settlement_id INTEGER REFERENCES settlements(id), "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "threshold_kg INTEGER NOT NULL DEFAULT 0, "
            "qualifying_kg INTEGER NOT NULL DEFAULT 0, "
            "rate_bp INTEGER NOT NULL DEFAULT 0, "
            "accrued_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'accruing')",
            "CREATE TABLE deductions ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + "settlement_id INTEGER REFERENCES settlements(id), "
            "shipment_id INTEGER REFERENCES shipments(id), "
            "kind TEXT NOT NULL DEFAULT 'other', "
            + AMOUNT_CENTS_COLUMN
            + "rate_bp INTEGER NOT NULL DEFAULT 0, "
            "basis_kg INTEGER NOT NULL DEFAULT 0, "
            "reason TEXT NOT NULL DEFAULT '', " + PROPOSED_STATUS,
            "CREATE INDEX idx_credit_notes_party ON credit_notes (party_id)",
            "CREATE INDEX idx_credit_notes_invoice ON credit_notes (invoice_id)",
            "CREATE INDEX idx_rebates_party_period ON rebates (party_id, period_start)",
            "CREATE INDEX idx_deductions_settlement ON deductions (settlement_id)",
            "CREATE INDEX idx_deductions_party_kind ON deductions (party_id, kind)",
        ],
    ),
    (
        14,
        [
            "ALTER TABLE settlements ADD COLUMN price_cents_per_tonne INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE settlements ADD COLUMN rebate_rate_bp INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE settlements ADD COLUMN shipment_count INTEGER NOT NULL DEFAULT 0",
        ],
    ),
)
