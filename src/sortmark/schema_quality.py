"""Quality, maintenance and invoicing schema."""

from __future__ import annotations

from sortmark.store import Migration

QUALITY_MIGRATIONS: tuple[Migration, ...] = (
    (
        6,
        [
            "CREATE TABLE quality_samples ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "sample_kg INTEGER NOT NULL, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "sampled_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE work_orders ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            "title TEXT NOT NULL, "
            "priority TEXT NOT NULL DEFAULT 'normal', "
            "opened_on TEXT NOT NULL, "
            "closed_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE TABLE invoices ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "shipment_id INTEGER REFERENCES shipments(id), "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_bp INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "issued_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
        ],
    ),
)
