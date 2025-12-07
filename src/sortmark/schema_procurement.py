"""Procurement schema: requisitions, orders, receipts, invoices.

Migration versions are global and append-only; procurement owns
45 to 47. Quantities are whole units, money integer cents, tax and
tolerance basis points. Optional links (the requisition behind an
order, the receipt behind a match) are nullable foreign keys, and
every status column carries the lifecycle default its spec declares
so a bare insert lands in the same state the record engine creates.
Indexes follow the report access paths: open orders by promised
date, invoices by due date, lines by their parent document.
"""

from sortmark.store import (
    AMOUNT_CENTS_COLUMN,
    CODE_COLUMN,
    DRAFT_STATUS,
    DUE_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    OPTIONAL_MATERIAL_ID_COLUMN,
    OPTIONAL_PARTY_ID_COLUMN,
    PARTY_ID_COLUMN,
    PROPOSED_STATUS,
    RECEIVED_ON_COLUMN,
    RECEIVED_STATUS,
    TITLE_COLUMN,
    TOTAL_CENTS_COLUMN,
    UNIT_COST_CENTS_COLUMN,
    Migration,
)

PROCUREMENT_MIGRATIONS: tuple[Migration, ...] = (
    (
        45,
        [
            "CREATE TABLE purchase_requisitions ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + OPTIONAL_PARTY_ID_COLUMN
            + "requester TEXT NOT NULL, "
            + TITLE_COLUMN
            + "priority TEXT NOT NULL DEFAULT 'normal', "
            "needed_on TEXT NOT NULL, "
            "estimated_cents INTEGER NOT NULL DEFAULT 0, "
            "justification TEXT NOT NULL DEFAULT '', " + DRAFT_STATUS,
            "CREATE TABLE requisition_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "requisition_id INTEGER NOT NULL REFERENCES purchase_requisitions(id), "
            + OPTIONAL_MATERIAL_ID_COLUMN
            + "description TEXT NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 1, "
            + UNIT_COST_CENTS_COLUMN
            + "unit_label TEXT NOT NULL DEFAULT '')",
            "CREATE INDEX idx_requisitions_facility ON purchase_requisitions (facility_id, status)",
            "CREATE INDEX idx_requisitions_needed ON purchase_requisitions (status, needed_on)",
            "CREATE INDEX idx_requisition_lines_parent ON requisition_lines (requisition_id)",
        ],
    ),
    (
        46,
        [
            "CREATE TABLE purchase_orders ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PARTY_ID_COLUMN
            + "requisition_id INTEGER REFERENCES purchase_requisitions(id), "
            "ordered_on TEXT NOT NULL, "
            "promised_on TEXT NOT NULL, "
            "subtotal_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_bp INTEGER NOT NULL DEFAULT 0, "
            "tax_cents INTEGER NOT NULL DEFAULT 0, "
            + TOTAL_CENTS_COLUMN
            + "delivery_note TEXT NOT NULL DEFAULT '', "
            + DRAFT_STATUS,
            "CREATE TABLE purchase_order_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "order_id INTEGER NOT NULL REFERENCES purchase_orders(id), "
            + OPTIONAL_MATERIAL_ID_COLUMN
            + "description TEXT NOT NULL, "
            "quantity_ordered INTEGER NOT NULL DEFAULT 1, "
            "quantity_received INTEGER NOT NULL DEFAULT 0, "
            "unit_cost_cents INTEGER NOT NULL DEFAULT 0)",
            "CREATE INDEX idx_orders_party ON purchase_orders (party_id, status)",
            "CREATE INDEX idx_orders_promised ON purchase_orders (status, promised_on)",
            "CREATE INDEX idx_order_lines_parent ON purchase_order_lines (order_id)",
        ],
    ),
    (
        47,
        [
            "CREATE TABLE goods_receipts ("
            + ID_COLUMN
            + CODE_COLUMN
            + "order_id INTEGER NOT NULL REFERENCES purchase_orders(id), "
            + RECEIVED_ON_COLUMN
            + "receiver TEXT NOT NULL, "
            "delivery_ref TEXT NOT NULL DEFAULT '', "
            "quantity_received INTEGER NOT NULL DEFAULT 0, "
            "quantity_rejected INTEGER NOT NULL DEFAULT 0, "
            "received_value_cents INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE TABLE receipt_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "receipt_id INTEGER NOT NULL REFERENCES goods_receipts(id), "
            "order_line_id INTEGER NOT NULL REFERENCES purchase_order_lines(id), "
            "quantity_received INTEGER NOT NULL DEFAULT 0, "
            "quantity_rejected INTEGER NOT NULL DEFAULT 0, "
            + UNIT_COST_CENTS_COLUMN
            + "rejection_reason TEXT NOT NULL DEFAULT '')",
            "CREATE TABLE supplier_invoices ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + "order_id INTEGER REFERENCES purchase_orders(id), "
            "invoice_ref TEXT NOT NULL, "
            + ISSUED_ON_COLUMN
            + DUE_ON_COLUMN
            + AMOUNT_CENTS_COLUMN
            + "tax_cents INTEGER NOT NULL DEFAULT 0, "
            "matched_cents INTEGER NOT NULL DEFAULT 0, " + RECEIVED_STATUS,
            "CREATE TABLE invoice_matches ("
            + ID_COLUMN
            + CODE_COLUMN
            + "invoice_id INTEGER NOT NULL REFERENCES supplier_invoices(id), "
            "order_id INTEGER NOT NULL REFERENCES purchase_orders(id), "
            "receipt_id INTEGER REFERENCES goods_receipts(id), "
            "invoiced_cents INTEGER NOT NULL DEFAULT 0, "
            "received_value_cents INTEGER NOT NULL DEFAULT 0, "
            "variance_cents INTEGER NOT NULL DEFAULT 0, "
            "tolerance_bp INTEGER NOT NULL DEFAULT 0, "
            "matched_on TEXT NOT NULL, " + PROPOSED_STATUS,
            "CREATE INDEX idx_receipts_order ON goods_receipts (order_id, status)",
            "CREATE INDEX idx_receipt_lines_parent ON receipt_lines (receipt_id)",
            "CREATE INDEX idx_supplier_invoices_party ON supplier_invoices (party_id, status)",
            "CREATE INDEX idx_supplier_invoices_due ON supplier_invoices (status, due_on)",
            "CREATE INDEX idx_invoice_matches_invoice ON invoice_matches (invoice_id, status)",
        ],
    ),
)
