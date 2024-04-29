"""Compliance schema: accreditation, evidence, returns, visits.

Migration versions are global and append-only; compliance owns
63 to 65. Weights are integer kilograms and money integer cents,
matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import CODE_COLUMN, FACILITY_ID_COLUMN, ID_COLUMN, Migration

COMPLIANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        63,
        [
            "CREATE TABLE accreditations ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "scheme TEXT NOT NULL DEFAULT 'packaging', "
            "reference TEXT NOT NULL, "
            "issued_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL, "
            "annual_limit_kg INTEGER NOT NULL DEFAULT 0, "
            "issued_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE evidence_notes ("
            + ID_COLUMN
            + CODE_COLUMN
            + "accreditation_id INTEGER NOT NULL REFERENCES accreditations(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "issued_on TEXT NOT NULL, "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "remaining_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'issued')",
            "CREATE TABLE producer_returns ("
            + ID_COLUMN
            + CODE_COLUMN
            + "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "declared_kg INTEGER NOT NULL DEFAULT 0, "
            "evidenced_kg INTEGER NOT NULL DEFAULT 0, "
            "shortfall_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_accreditations_facility ON accreditations (facility_id, status)",
            "CREATE INDEX idx_evidence_notes_material ON evidence_notes (material_id, status)",
            "CREATE INDEX idx_producer_returns_party ON producer_returns (party_id, status)",
        ],
    ),
    (
        64,
        [
            "CREATE TABLE return_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "return_id INTEGER NOT NULL REFERENCES producer_returns(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "declared_kg INTEGER NOT NULL DEFAULT 0, "
            "evidenced_kg INTEGER NOT NULL DEFAULT 0, "
            "shortfall_kg INTEGER NOT NULL DEFAULT 0)",
            "CREATE TABLE regulatory_submissions ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'quarterly_return', "
            "period TEXT NOT NULL, "
            "due_on TEXT NOT NULL, "
            "submitted_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE permit_returns ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "permit_ref TEXT NOT NULL, "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "tonnes_kg INTEGER NOT NULL DEFAULT 0, "
            "breaches INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_return_lines_return ON return_lines (return_id)",
            "CREATE INDEX idx_regulatory_submissions_due ON regulatory_submissions (due_on)",
            "CREATE INDEX idx_permit_returns_facility ON permit_returns (facility_id, status)",
        ],
    ),
    (
        65,
        [
            "CREATE TABLE obligations ("
            + ID_COLUMN
            + CODE_COLUMN
            + "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "material_id INTEGER REFERENCES materials(id), "
            "obligation_kg INTEGER NOT NULL DEFAULT 0, "
            "fulfilled_kg INTEGER NOT NULL DEFAULT 0, "
            "deadline_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE TABLE regulator_visits ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "visited_on TEXT NOT NULL, "
            "inspector TEXT NOT NULL, "
            "findings INTEGER NOT NULL DEFAULT 0, "
            "major_findings INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE INDEX idx_obligations_deadline ON obligations (deadline_on, status)",
            "CREATE INDEX idx_regulator_visits_facility ON regulator_visits (facility_id)",
        ],
    ),
)
