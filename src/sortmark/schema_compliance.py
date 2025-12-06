"""Compliance schema: accreditation, evidence, returns, visits.

Migration versions are global and append-only; compliance owns
63 to 65. Weights are integer kilograms and money integer cents,
matching the entity specs.
"""

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    DRAFT_STATUS,
    DUE_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    ISSUED_STATUS,
    MATERIAL_ID_COLUMN,
    OPEN_STATUS,
    OPTIONAL_MATERIAL_ID_COLUMN,
    PARTY_ID_COLUMN,
    PERIOD_END_COLUMN,
    PERIOD_START_COLUMN,
    PRICE_PER_TONNE_COLUMN,
    SCHEDULED_STATUS,
    Migration,
)

COMPLIANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        63,
        [
            "CREATE TABLE accreditations ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "scheme TEXT NOT NULL DEFAULT 'packaging', "
            "reference TEXT NOT NULL, " + ISSUED_ON_COLUMN + "expires_on TEXT NOT NULL, "
            "annual_limit_kg INTEGER NOT NULL DEFAULT 0, "
            "issued_kg INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE evidence_notes ("
            + ID_COLUMN
            + CODE_COLUMN
            + "accreditation_id INTEGER NOT NULL REFERENCES accreditations(id), "
            + MATERIAL_ID_COLUMN
            + PARTY_ID_COLUMN
            + ISSUED_ON_COLUMN
            + "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "remaining_kg INTEGER NOT NULL DEFAULT 0, " + PRICE_PER_TONNE_COLUMN + ISSUED_STATUS,
            "CREATE TABLE producer_returns ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "declared_kg INTEGER NOT NULL DEFAULT 0, "
            "evidenced_kg INTEGER NOT NULL DEFAULT 0, "
            "shortfall_kg INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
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
            + MATERIAL_ID_COLUMN
            + "declared_kg INTEGER NOT NULL DEFAULT 0, "
            "evidenced_kg INTEGER NOT NULL DEFAULT 0, "
            "shortfall_kg INTEGER NOT NULL DEFAULT 0)",
            "CREATE TABLE regulatory_submissions ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'quarterly_return', "
            "period TEXT NOT NULL, "
            + DUE_ON_COLUMN
            + "submitted_on TEXT NOT NULL DEFAULT '', "
            + DRAFT_STATUS,
            "CREATE TABLE permit_returns ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "permit_ref TEXT NOT NULL, "
            + PERIOD_START_COLUMN
            + PERIOD_END_COLUMN
            + "tonnes_kg INTEGER NOT NULL DEFAULT 0, "
            "breaches INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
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
            + PARTY_ID_COLUMN
            + OPTIONAL_MATERIAL_ID_COLUMN
            + "obligation_kg INTEGER NOT NULL DEFAULT 0, "
            "fulfilled_kg INTEGER NOT NULL DEFAULT 0, "
            "deadline_on TEXT NOT NULL, " + OPEN_STATUS,
            "CREATE TABLE regulator_visits ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "visited_on TEXT NOT NULL, "
            "inspector TEXT NOT NULL, "
            "findings INTEGER NOT NULL DEFAULT 0, "
            "major_findings INTEGER NOT NULL DEFAULT 0, " + SCHEDULED_STATUS,
            "CREATE INDEX idx_obligations_deadline ON obligations (deadline_on, status)",
            "CREATE INDEX idx_regulator_visits_facility ON regulator_visits (facility_id)",
        ],
    ),
)
