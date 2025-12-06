"""Contracts and tenders schema.

Migration versions are global and append-only; the contracts slice
owns versions 30 to 32. The ``contracts`` table itself already
exists (stock domain): a contract is one party, one material, a
price per tonne and a term. This slice adds the commercial
machinery around it — tenders that award contracts, the committed
lines under a contract, signed amendments, delivery milestones,
index-linked price reviews and the service credits a missed
milestone earns. Money is integer cents, weights integer
kilograms and scores integer basis points throughout. References
are real foreign keys, and optional links (a milestone not tied to
one line, a review not tied to a published index) are nullable
rather than sentinel ids.
"""

from sortmark.store import (
    AMOUNT_CENTS_COLUMN,
    CODE_COLUMN,
    DRAFT_STATUS,
    DUE_ON_COLUMN,
    ENDS_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    MATERIAL_ID_COLUMN,
    PARTY_ID_COLUMN,
    PENDING_STATUS,
    PRICE_PER_TONNE_COLUMN,
    STARTS_ON_COLUMN,
    TITLE_COLUMN,
    Migration,
)

CONTRACT_MIGRATIONS: tuple[Migration, ...] = (
    (
        30,
        [
            "CREATE TABLE tenders ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + TITLE_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'offtake', "
            "estimated_kg INTEGER NOT NULL DEFAULT 0, "
            "opens_on TEXT NOT NULL, "
            "closes_on TEXT NOT NULL, "
            "price_weight_bp INTEGER NOT NULL DEFAULT 6000, "
            "quality_weight_bp INTEGER NOT NULL DEFAULT 2500, "
            "service_weight_bp INTEGER NOT NULL DEFAULT 1500, "
            "awarded_contract_id INTEGER REFERENCES contracts(id), " + DRAFT_STATUS,
            "CREATE TABLE tender_bids ("
            + ID_COLUMN
            + CODE_COLUMN
            + "tender_id INTEGER NOT NULL REFERENCES tenders(id), "
            + PARTY_ID_COLUMN
            + PRICE_PER_TONNE_COLUMN
            + "offered_kg INTEGER NOT NULL DEFAULT 0, "
            "quality_score_bp INTEGER NOT NULL DEFAULT 0, "
            "service_score_bp INTEGER NOT NULL DEFAULT 0, "
            "price_score_bp INTEGER NOT NULL DEFAULT 0, "
            "total_score_bp INTEGER NOT NULL DEFAULT 0, "
            "submitted_on TEXT NOT NULL, "
            "valid_until TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'submitted')",
            "CREATE INDEX idx_tenders_status_closes ON tenders (status, closes_on)",
            "CREATE INDEX idx_tenders_material ON tenders (material_id)",
            "CREATE INDEX idx_tender_bids_tender ON tender_bids (tender_id, status)",
            "CREATE INDEX idx_tender_bids_party ON tender_bids (party_id)",
        ],
    ),
    (
        31,
        [
            "CREATE TABLE contract_lines ("
            + ID_COLUMN
            + CODE_COLUMN
            + "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            + MATERIAL_ID_COLUMN
            + "facility_id INTEGER REFERENCES facilities(id), "
            "committed_kg INTEGER NOT NULL DEFAULT 0, "
            "delivered_kg INTEGER NOT NULL DEFAULT 0, "
            + PRICE_PER_TONNE_COLUMN
            + STARTS_ON_COLUMN
            + ENDS_ON_COLUMN
            + PENDING_STATUS,
            "CREATE TABLE contract_amendments ("
            + ID_COLUMN
            + CODE_COLUMN
            + "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "line_id INTEGER REFERENCES contract_lines(id), "
            "kind TEXT NOT NULL DEFAULT 'other', "
            "summary TEXT NOT NULL, "
            "effective_on TEXT NOT NULL, "
            "signed_on TEXT NOT NULL DEFAULT '', "
            "insurance_expires_on TEXT NOT NULL DEFAULT '', "
            "new_ends_on TEXT NOT NULL DEFAULT '', "
            "new_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "delta_kg INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE INDEX idx_contract_lines_contract ON contract_lines (contract_id, status)",
            "CREATE INDEX idx_contract_lines_material ON contract_lines (material_id)",
            "CREATE INDEX idx_contract_amendments_contract "
            "ON contract_amendments (contract_id, status)",
            "CREATE INDEX idx_contract_amendments_line ON contract_amendments (line_id)",
        ],
    ),
    (
        32,
        [
            "CREATE TABLE contract_milestones ("
            + ID_COLUMN
            + CODE_COLUMN
            + "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "line_id INTEGER REFERENCES contract_lines(id), "
            + TITLE_COLUMN
            + DUE_ON_COLUMN
            + "target_kg INTEGER NOT NULL DEFAULT 0, "
            "achieved_kg INTEGER NOT NULL DEFAULT 0, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "credit_rate_bp INTEGER NOT NULL DEFAULT 0, "
            "late_rate_bp_per_day INTEGER NOT NULL DEFAULT 0, " + PENDING_STATUS,
            "CREATE TABLE price_reviews ("
            + ID_COLUMN
            + CODE_COLUMN
            + "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "price_index_id INTEGER REFERENCES price_indexes(id), "
            "reviewed_on TEXT NOT NULL, "
            "effective_on TEXT NOT NULL, "
            "old_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "index_movement_bp INTEGER NOT NULL DEFAULT 0, "
            "cap_bp INTEGER NOT NULL DEFAULT 0, "
            "floor_bp INTEGER NOT NULL DEFAULT 0, "
            "applied_movement_bp INTEGER NOT NULL DEFAULT 0, "
            "new_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, " + DRAFT_STATUS,
            "CREATE TABLE service_credits ("
            + ID_COLUMN
            + CODE_COLUMN
            + "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "milestone_id INTEGER REFERENCES contract_milestones(id), "
            "kind TEXT NOT NULL DEFAULT 'shortfall', "
            "basis_cents INTEGER NOT NULL DEFAULT 0, "
            "rate_bp INTEGER NOT NULL DEFAULT 0, "
            + AMOUNT_CENTS_COLUMN
            + ISSUED_ON_COLUMN
            + "status TEXT NOT NULL DEFAULT 'accrued')",
            "CREATE INDEX idx_contract_milestones_contract "
            "ON contract_milestones (contract_id, status)",
            "CREATE INDEX idx_contract_milestones_due ON contract_milestones (status, due_on)",
            "CREATE INDEX idx_price_reviews_contract ON price_reviews (contract_id, reviewed_on)",
            "CREATE INDEX idx_service_credits_contract ON service_credits (contract_id, status)",
            "CREATE INDEX idx_service_credits_milestone ON service_credits (milestone_id)",
            "CREATE INDEX idx_tenders_facility ON tenders (facility_id)",
            "CREATE INDEX idx_contract_lines_facility ON contract_lines (facility_id)",
        ],
    ),
)
