"""Contract report queries: fulfilment, tenders, milestones."""

from __future__ import annotations

from sortmark.contracts import fulfilment_bp
from sortmark.money import kg_value_cents
from sortmark.records import row_int
from sortmark.store import Store

COMMITTED_LINE_STATUSES = "status IN ('pending', 'active', 'fulfilled')"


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
