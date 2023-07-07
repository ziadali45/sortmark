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

from __future__ import annotations

from sortmark.store import Migration

CONTRACT_MIGRATIONS: tuple[Migration, ...] = (
    (
        30,
        [
            "CREATE TABLE tenders ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "title TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'offtake', "
            "estimated_kg INTEGER NOT NULL DEFAULT 0, "
            "opens_on TEXT NOT NULL, "
            "closes_on TEXT NOT NULL, "
            "price_weight_bp INTEGER NOT NULL DEFAULT 6000, "
            "quality_weight_bp INTEGER NOT NULL DEFAULT 2500, "
            "service_weight_bp INTEGER NOT NULL DEFAULT 1500, "
            "awarded_contract_id INTEGER REFERENCES contracts(id), "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE tender_bids ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "tender_id INTEGER NOT NULL REFERENCES tenders(id), "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "offered_kg INTEGER NOT NULL DEFAULT 0, "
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "material_id INTEGER NOT NULL REFERENCES materials(id), "
            "facility_id INTEGER REFERENCES facilities(id), "
            "committed_kg INTEGER NOT NULL DEFAULT 0, "
            "delivered_kg INTEGER NOT NULL DEFAULT 0, "
            "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE TABLE contract_amendments ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "line_id INTEGER REFERENCES contract_lines(id), "
            "kind TEXT NOT NULL DEFAULT 'other', "
            "summary TEXT NOT NULL, "
            "effective_on TEXT NOT NULL, "
            "signed_on TEXT NOT NULL DEFAULT '', "
            "insurance_expires_on TEXT NOT NULL DEFAULT '', "
            "new_ends_on TEXT NOT NULL DEFAULT '', "
            "new_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "delta_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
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
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "line_id INTEGER REFERENCES contract_lines(id), "
            "title TEXT NOT NULL, "
            "due_on TEXT NOT NULL, "
            "target_kg INTEGER NOT NULL DEFAULT 0, "
            "achieved_kg INTEGER NOT NULL DEFAULT 0, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "credit_rate_bp INTEGER NOT NULL DEFAULT 0, "
            "late_rate_bp_per_day INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE TABLE price_reviews ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "price_index_id INTEGER REFERENCES price_indexes(id), "
            "reviewed_on TEXT NOT NULL, "
            "effective_on TEXT NOT NULL, "
            "old_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "index_movement_bp INTEGER NOT NULL DEFAULT 0, "
            "cap_bp INTEGER NOT NULL DEFAULT 0, "
            "floor_bp INTEGER NOT NULL DEFAULT 0, "
            "applied_movement_bp INTEGER NOT NULL DEFAULT 0, "
            "new_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE service_credits ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "contract_id INTEGER NOT NULL REFERENCES contracts(id), "
            "milestone_id INTEGER REFERENCES contract_milestones(id), "
            "kind TEXT NOT NULL DEFAULT 'shortfall', "
            "basis_cents INTEGER NOT NULL DEFAULT 0, "
            "rate_bp INTEGER NOT NULL DEFAULT 0, "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "issued_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'accrued')",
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
