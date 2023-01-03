"""Commercial schema: price indexes, settlements and payments.

Migration versions are global and append-only; the commercial slice
owns versions 12 to 14. Money is integer cents, weights integer
kilograms and percentages integer basis points throughout, matching
the rest of the schema. References are real foreign keys so a
settlement can never point at a party or shipment that does not
exist, and optional links (a payment not yet allocated to an
invoice) are nullable rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

COMMERCIAL_MIGRATIONS: tuple[Migration, ...] = (
    (
        12,
        [
            "CREATE TABLE price_indexes ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "index_name TEXT NOT NULL, "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "index_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "movement_bp INTEGER NOT NULL DEFAULT 0, "
            "source TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE settlements ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "shipment_id INTEGER REFERENCES shipments(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "total_kg INTEGER NOT NULL DEFAULT 0, "
            "gross_cents INTEGER NOT NULL DEFAULT 0, "
            "deductions_cents INTEGER NOT NULL DEFAULT 0, "
            "rebate_cents INTEGER NOT NULL DEFAULT 0, "
            "net_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE payments ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "invoice_id INTEGER REFERENCES invoices(id), "
            "settlement_id INTEGER REFERENCES settlements(id), "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "allocated_cents INTEGER NOT NULL DEFAULT 0, "
            "method TEXT NOT NULL DEFAULT 'bank_transfer', "
            "received_on TEXT NOT NULL, "
            "reference TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'received')",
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "invoice_id INTEGER REFERENCES invoices(id), "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "applied_cents INTEGER NOT NULL DEFAULT 0, "
            "reason TEXT NOT NULL DEFAULT 'other', "
            "issued_on TEXT NOT NULL, "
            "note TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE rebates ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "settlement_id INTEGER REFERENCES settlements(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "threshold_kg INTEGER NOT NULL DEFAULT 0, "
            "qualifying_kg INTEGER NOT NULL DEFAULT 0, "
            "rate_bp INTEGER NOT NULL DEFAULT 0, "
            "accrued_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'accruing')",
            "CREATE TABLE deductions ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "settlement_id INTEGER REFERENCES settlements(id), "
            "shipment_id INTEGER REFERENCES shipments(id), "
            "kind TEXT NOT NULL DEFAULT 'other', "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "rate_bp INTEGER NOT NULL DEFAULT 0, "
            "basis_kg INTEGER NOT NULL DEFAULT 0, "
            "reason TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'proposed')",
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
