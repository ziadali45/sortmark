"""Contract milestone settlement, periodic maintenance and reports.

Completing a milestone, applying an index-linked price review and
the expiry/renewal sweep are the periodic operations that keep a
live contract honest; each runs in one transaction through the
declared status transitions, with exact cents from
:mod:`sortmark.contracts` and :mod:`sortmark.money`. The reports
below aggregate in SQL and only divide in Python, so a reported
fulfilment rate or committed value reproduces from stored totals.
Committed volume counts lines that are pending, active or
fulfilled — a cancelled line is no longer a commitment.
"""

from __future__ import annotations

from sortmark.contracts import fulfilment_bp, indexed_price_cents, service_credit_cents
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import kg_value_cents
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date

COMMITTED_LINE_STATUSES = "status IN ('pending', 'active', 'fulfilled')"


def complete_milestone(
    store: Store,
    registry: SpecRegistry,
    milestone_id: int,
    *,
    achieved_kg: int,
    completed_on: str,
    credit_code: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Settle a pending milestone against what was actually delivered.

    Met only when the target volume arrived by the due date. A
    short or late milestone is ``missed`` and earns a service
    credit (see :func:`sortmark.contracts.service_credit_cents`)
    priced at the line price when tied to a line, else the
    contract price; the credit is created ``accrued`` in the same
    transaction and needs ``credit_code``. Achieved kilograms are
    added to the tied line's delivered total.
    """
    if isinstance(achieved_kg, bool) or not isinstance(achieved_kg, int) or achieved_kg < 0:
        raise ValidationError("achieved_kg must be a non-negative integer")
    require_date("completed_on", completed_on)
    milestone = get_record(store, registry, "contract-milestone", milestone_id)
    if str(milestone["status"]) != "pending":
        raise ConflictError(f"milestone {milestone['code']} is {milestone['status']}, not pending")
    contract = get_record(store, registry, "contract", row_int(milestone, "contract_id"))
    line = None
    price = row_int(contract, "price_cents_per_tonne")
    if milestone["line_id"] is not None:
        line = get_record(store, registry, "contract-line", row_int(milestone, "line_id"))
        price = row_int(line, "price_cents_per_tonne")
    days_late = max(0, days_between("due_on", milestone["due_on"], "completed_on", completed_on))
    credit = service_credit_cents(
        target_kg=row_int(milestone, "target_kg"),
        achieved_kg=achieved_kg,
        price_cents_per_tonne=price,
        credit_rate_bp=row_int(milestone, "credit_rate_bp"),
        days_late=days_late,
        late_rate_bp_per_day=row_int(milestone, "late_rate_bp_per_day"),
    )
    met = achieved_kg >= row_int(milestone, "target_kg") and days_late == 0
    if credit.amount_cents > 0 and not credit_code:
        raise ValidationError("a missed milestone earning credit needs credit_code")
    with store.transaction():
        update_record(
            store,
            registry,
            "contract-milestone",
            milestone_id,
            {"achieved_kg": achieved_kg, "completed_on": completed_on},
            actor=actor,
        )
        settled = transition_record(
            store,
            registry,
            "contract-milestone",
            milestone_id,
            "met" if met else "missed",
            actor=actor,
        )
        if line is not None and achieved_kg > 0:
            update_record(
                store,
                registry,
                "contract-line",
                row_int(line, "id"),
                {"delivered_kg": row_int(line, "delivered_kg") + achieved_kg},
                actor=actor,
            )
        credit_row = None
        if credit.amount_cents > 0:
            credit_row = create_record(
                store,
                registry,
                "service-credit",
                {
                    "code": credit_code,
                    "contract_id": row_int(contract, "id"),
                    "milestone_id": milestone_id,
                    "kind": credit.kind,
                    "basis_cents": credit.milestone_value_cents,
                    "rate_bp": row_int(milestone, "credit_rate_bp"),
                    "amount_cents": credit.amount_cents,
                    "issued_on": completed_on,
                },
                actor=actor,
            )
    return {"milestone": settled, "credit": credit_row, "days_late": days_late}


def apply_price_review(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    contract_id: int,
    reviewed_on: str,
    effective_on: str,
    index_movement_bp: int,
    cap_bp: int,
    floor_bp: int,
    price_index_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Apply an index-linked price review to an active contract.

    The movement is clamped to the cap/floor collar, the review is
    stored ``applied`` with old/new prices, and the contract price
    plus every pending/active line price move together in one
    transaction. A named price index must be published and cover
    the contract material — reviews reference the commercial
    domain's index, they never restate it.
    """
    require_date("reviewed_on", reviewed_on)
    require_date("effective_on", effective_on)
    contract = get_record(store, registry, "contract", contract_id)
    if str(contract["status"]) != "active":
        raise ConflictError(f"contract {contract['code']} is {contract['status']}, not active")
    if price_index_id is not None:
        index = get_record(store, registry, "price-index", price_index_id)
        if str(index["status"]) != "published":
            raise ConflictError(f"price index {index['code']} is {index['status']}, not published")
        if row_int(index, "material_id") != row_int(contract, "material_id"):
            raise ConflictError(f"price index {index['code']} is for another material")
    old_price = row_int(contract, "price_cents_per_tonne")
    applied, new_price = indexed_price_cents(
        old_price, index_movement_bp, cap_bp=cap_bp, floor_bp=floor_bp
    )
    values: dict[str, object] = {
        "code": code,
        "contract_id": contract_id,
        "reviewed_on": reviewed_on,
        "effective_on": effective_on,
        "old_price_cents_per_tonne": old_price,
        "index_movement_bp": index_movement_bp,
        "cap_bp": cap_bp,
        "floor_bp": floor_bp,
        "applied_movement_bp": applied,
        "new_price_cents_per_tonne": new_price,
    }
    if price_index_id is not None:
        values["price_index_id"] = price_index_id
    with store.transaction():
        review = create_record(store, registry, "price-review", values, actor=actor)
        review = transition_record(
            store, registry, "price-review", row_int(review, "id"), "applied", actor=actor
        )
        update_record(
            store,
            registry,
            "contract",
            contract_id,
            {"price_cents_per_tonne": new_price},
            actor=actor,
        )
        lines = store.query(
            "SELECT id FROM contract_lines WHERE contract_id = ? "
            "AND status IN ('pending', 'active') ORDER BY id",
            (contract_id,),
        )
        for line in lines:
            update_record(
                store,
                registry,
                "contract-line",
                row_int(line, "id"),
                {"price_cents_per_tonne": new_price},
                actor=actor,
            )
    return review


def sweep_contracts(
    store: Store,
    registry: SpecRegistry,
    *,
    on_date: str,
    renew_within_days: int = 30,
    actor: str = "cli",
) -> dict[str, object]:
    """Expire active contracts past their term; list renewal candidates.

    Expiry is a status transition, never a delete. Contracts still
    active but ending within ``renew_within_days`` are reported for
    renewal (an extension amendment), not touched.
    """
    require_date("on_date", on_date)
    if isinstance(renew_within_days, bool) or not isinstance(renew_within_days, int):
        raise ValidationError("renew_within_days must be an integer")
    if renew_within_days < 0:
        raise ValidationError("renew_within_days must be non-negative")
    expired: list[dict[str, object]] = []
    with store.transaction():
        stale = store.query(
            "SELECT id FROM contracts WHERE status = 'active' AND ends_on < ? ORDER BY ends_on, id",
            (on_date,),
        )
        for row in stale:
            expired.append(
                transition_record(
                    store, registry, "contract", row_int(row, "id"), "expired", actor=actor
                )
            )
    renewals = store.query(
        "SELECT id, code, party_id, material_id, ends_on, price_cents_per_tonne "
        "FROM contracts WHERE status = 'active' AND ends_on >= ? "
        "AND ends_on <= date(?, '+' || ? || ' days') ORDER BY ends_on, code",
        (on_date, on_date, renew_within_days),
    )
    return {"expired": expired, "renewal_candidates": renewals}


def committed_vs_delivered(store: Store) -> list[dict[str, object]]:
    """Committed versus delivered kg per contract, with fulfilment bp.

    Shortfall is floored at zero per contract; over-delivery shows
    as fulfilment above 10000 bp rather than being hidden.
    """
    rows = store.query(
        "SELECT c.id AS contract_id, c.code AS contract_code, c.party_id, "
        "c.material_id, c.status, COUNT(l.id) AS lines, "
        "COALESCE(SUM(l.committed_kg), 0) AS committed_kg, "
        "COALESCE(SUM(l.delivered_kg), 0) AS delivered_kg "
        "FROM contracts c LEFT JOIN contract_lines l "
        f"ON l.contract_id = c.id AND l.{COMMITTED_LINE_STATUSES} "
        "GROUP BY c.id ORDER BY c.code"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        committed = row_int(row, "committed_kg")
        delivered = row_int(row, "delivered_kg")
        report.append(
            {
                **row,
                "shortfall_kg": max(0, committed - delivered),
                "fulfilment_bp": fulfilment_bp(delivered, committed),
            }
        )
    return report


def line_fulfilment(store: Store, contract_id: int) -> list[dict[str, object]]:
    """Per-line committed/delivered/shortfall for one contract."""
    rows = store.query(
        "SELECT id AS line_id, code, material_id, facility_id, committed_kg, "
        "delivered_kg, price_cents_per_tonne, starts_on, ends_on, status "
        "FROM contract_lines WHERE contract_id = ? ORDER BY starts_on, id",
        (contract_id,),
    )
    return [
        {
            **row,
            "shortfall_kg": max(0, row_int(row, "committed_kg") - row_int(row, "delivered_kg")),
            "fulfilment_bp": fulfilment_bp(
                row_int(row, "delivered_kg"), row_int(row, "committed_kg")
            ),
            "committed_value_cents": kg_value_cents(
                row_int(row, "committed_kg"), row_int(row, "price_cents_per_tonne")
            ),
        }
        for row in rows
    ]


def contract_status_totals(store: Store) -> list[dict[str, object]]:
    """Contract count and committed kg per lifecycle status."""
    return store.query(
        "SELECT c.status, COUNT(DISTINCT c.id) AS contracts, "
        "COALESCE(SUM(l.committed_kg), 0) AS committed_kg, "
        "COALESCE(SUM(l.delivered_kg), 0) AS delivered_kg "
        "FROM contracts c LEFT JOIN contract_lines l "
        f"ON l.contract_id = c.id AND l.{COMMITTED_LINE_STATUSES} "
        "GROUP BY c.status ORDER BY c.status"
    )


def tender_pipeline(store: Store) -> list[dict[str, object]]:
    """Tender count, estimated kg and live bids per tender status."""
    return store.query(
        "SELECT t.status, COUNT(*) AS tenders, SUM(t.estimated_kg) AS estimated_kg, "
        "COALESCE(SUM(b.live_bids), 0) AS live_bids, COALESCE(SUM(b.bids), 0) AS bids "
        "FROM tenders t LEFT JOIN ("
        "SELECT tender_id, COUNT(*) AS bids, "
        "SUM(CASE WHEN status IN ('submitted', 'shortlisted') THEN 1 ELSE 0 END) "
        "AS live_bids FROM tender_bids GROUP BY tender_id"
        ") b ON b.tender_id = t.id "
        "GROUP BY t.status ORDER BY t.status"
    )


def bid_rankings(store: Store, tender_id: int) -> list[dict[str, object]]:
    """Stored bid scores for one tender, in award order."""
    return store.query(
        "SELECT id AS bid_id, code, party_id, price_cents_per_tonne, offered_kg, "
        "price_score_bp, quality_score_bp, service_score_bp, total_score_bp, status "
        "FROM tender_bids WHERE tender_id = ? "
        "ORDER BY total_score_bp DESC, price_cents_per_tonne, id",
        (tender_id,),
    )


def milestone_outcomes(store: Store) -> list[dict[str, object]]:
    """Milestone count, target and achieved kg per outcome status."""
    return store.query(
        "SELECT status, COUNT(*) AS milestones, SUM(target_kg) AS target_kg, "
        "SUM(achieved_kg) AS achieved_kg FROM contract_milestones "
        "GROUP BY status ORDER BY status"
    )


def overdue_milestones(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Pending milestones whose due date has passed, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT id AS milestone_id, code, contract_id, line_id, title, due_on, "
        "target_kg, CAST(julianday(?) - julianday(due_on) AS INTEGER) AS days_overdue "
        "FROM contract_milestones WHERE status = 'pending' AND due_on < ? "
        "ORDER BY due_on, code",
        (on_date, on_date),
    )


def service_credit_totals(store: Store) -> list[dict[str, object]]:
    """Service credit count and exact cents per status and kind."""
    return store.query(
        "SELECT status, kind, COUNT(*) AS credits, SUM(basis_cents) AS basis_cents, "
        "SUM(amount_cents) AS amount_cents FROM service_credits "
        "GROUP BY status, kind ORDER BY status, kind"
    )


def expiring_contracts(
    store: Store, *, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Active contracts ending within the window, soonest first."""
    require_date("on_date", on_date)
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise ValidationError("within_days must be a non-negative integer")
    return store.query(
        "SELECT id AS contract_id, code, party_id, material_id, starts_on, ends_on, "
        "price_cents_per_tonne, "
        "CAST(julianday(ends_on) - julianday(?) AS INTEGER) AS days_remaining "
        "FROM contracts WHERE status = 'active' AND ends_on >= ? "
        "AND ends_on <= date(?, '+' || ? || ' days') ORDER BY ends_on, code",
        (on_date, on_date, on_date, within_days),
    )


def party_contract_exposure(store: Store) -> list[dict[str, object]]:
    """Active committed volume and exact value per counterparty.

    Value is summed line by line through ``kg_value_cents`` so the
    half-up rounding happens per line, exactly as invoicing would.
    """
    rows = store.query(
        "SELECT c.party_id, l.committed_kg, l.delivered_kg, l.price_cents_per_tonne "
        "FROM contracts c JOIN contract_lines l ON l.contract_id = c.id "
        f"WHERE c.status = 'active' AND l.{COMMITTED_LINE_STATUSES} "
        "ORDER BY c.party_id, l.id"
    )
    exposure: dict[int, dict[str, object]] = {}
    for row in rows:
        party_id = row_int(row, "party_id")
        entry = exposure.setdefault(
            party_id,
            {
                "party_id": party_id,
                "lines": 0,
                "committed_kg": 0,
                "delivered_kg": 0,
                "committed_value_cents": 0,
            },
        )
        entry["lines"] = row_int(entry, "lines") + 1
        entry["committed_kg"] = row_int(entry, "committed_kg") + row_int(row, "committed_kg")
        entry["delivered_kg"] = row_int(entry, "delivered_kg") + row_int(row, "delivered_kg")
        entry["committed_value_cents"] = row_int(entry, "committed_value_cents") + kg_value_cents(
            row_int(row, "committed_kg"), row_int(row, "price_cents_per_tonne")
        )
    return [exposure[party_id] for party_id in sorted(exposure)]


def price_review_history(store: Store, contract_id: int) -> list[dict[str, object]]:
    """Every price review on one contract, oldest first."""
    return store.query(
        "SELECT id AS review_id, code, price_index_id, reviewed_on, effective_on, "
        "old_price_cents_per_tonne, index_movement_bp, applied_movement_bp, "
        "new_price_cents_per_tonne, status FROM price_reviews "
        "WHERE contract_id = ? ORDER BY reviewed_on, id",
        (contract_id,),
    )


def unsigned_amendments(store: Store) -> list[dict[str, object]]:
    """Draft amendments still waiting for a signature, oldest first."""
    return store.query(
        "SELECT id AS amendment_id, code, contract_id, kind, summary, effective_on "
        "FROM contract_amendments WHERE status = 'draft' ORDER BY effective_on, code"
    )
