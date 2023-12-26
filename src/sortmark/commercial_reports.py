"""Commercial reports: every figure aggregated in SQL.

Settlements by party and month, receivables ageing, payments by
method, rebates accrued, deductions by kind and credit still to
apply. No report loads a whole table into Python; grouping,
bucketing and summing all happen in the query, so report cost
tracks the number of groups returned, not the ledger size.
"""

from __future__ import annotations

from sortmark.allocations import AGEING_BUCKETS
from sortmark.records import row_int
from sortmark.store import Store
from sortmark.validation import require_date


def settlements_by_party_month(
    store: Store, *, include_cancelled: bool = False
) -> list[dict[str, object]]:
    """Settlement count, kg and cents per party per period month."""
    clause = "" if include_cancelled else "WHERE status != 'cancelled' "
    return store.query(
        "SELECT party_id, substr(period_start, 1, 7) AS month, "
        "COUNT(*) AS settlements, SUM(total_kg) AS total_kg, "
        "SUM(gross_cents) AS gross_cents, "
        "SUM(deductions_cents) AS deductions_cents, "
        "SUM(rebate_cents) AS rebate_cents, SUM(net_cents) AS net_cents "
        f"FROM settlements {clause}"
        "GROUP BY party_id, month ORDER BY month, party_id"
    )


def settlement_status_totals(store: Store) -> list[dict[str, object]]:
    return store.query(
        "SELECT status, COUNT(*) AS settlements, SUM(total_kg) AS total_kg, "
        "SUM(net_cents) AS net_cents FROM settlements "
        "GROUP BY status ORDER BY status"
    )


def payments_by_method(
    store: Store, *, period_start: str | None = None, period_end: str | None = None
) -> list[dict[str, object]]:
    """Received and allocated cents per payment method, ex-reversed."""
    clauses = ["status != 'reversed'"]
    params: list[object] = []
    if period_start is not None:
        clauses.append("received_on >= ?")
        params.append(require_date("period_start", period_start))
    if period_end is not None:
        clauses.append("received_on <= ?")
        params.append(require_date("period_end", period_end))
    return store.query(
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS amount_cents, "
        "SUM(allocated_cents) AS allocated_cents, "
        "SUM(amount_cents - allocated_cents) AS unallocated_cents "
        f"FROM payments WHERE {' AND '.join(clauses)} "
        "GROUP BY method ORDER BY method",
        tuple(params),
    )


def rebate_accrued(store: Store) -> list[dict[str, object]]:
    """Rebate cents still accruing or earned, per party and material."""
    return store.query(
        "SELECT party_id, material_id, COUNT(*) AS rebates, "
        "SUM(qualifying_kg) AS qualifying_kg, SUM(accrued_cents) AS accrued_cents "
        "FROM rebates WHERE status IN ('accruing', 'earned') "
        "GROUP BY party_id, material_id ORDER BY party_id, material_id"
    )


def deductions_by_kind(store: Store) -> list[dict[str, object]]:
    """Applied deduction cents per kind; waived/proposed excluded."""
    return store.query(
        "SELECT kind, COUNT(*) AS deductions, SUM(amount_cents) AS amount_cents, "
        "SUM(basis_kg) AS basis_kg FROM deductions WHERE status = 'applied' "
        "GROUP BY kind ORDER BY kind"
    )


def credit_notes_outstanding(store: Store) -> list[dict[str, object]]:
    """Unapplied credit per party from issued credit notes."""
    return store.query(
        "SELECT party_id, COUNT(*) AS credit_notes, "
        "SUM(amount_cents) AS amount_cents, SUM(applied_cents) AS applied_cents, "
        "SUM(amount_cents - applied_cents) AS outstanding_cents "
        "FROM credit_notes WHERE status IN ('issued', 'partially_applied') "
        "GROUP BY party_id ORDER BY party_id"
    )


def receivables_ageing(
    store: Store, *, as_of: str, terms_days: int = 30, party_id: int | None = None
) -> dict[str, int]:
    """Outstanding invoice cents per ageing bucket, bucketed in SQL.

    Outstanding is total less allocated payments and applied
    credit, computed with aggregate joins; the bucket CASE uses
    julianday differences against the terms date. Every bucket is
    present in the result, zero when nothing falls in it.
    """
    require_date("as_of", as_of)
    party_clause = "AND i.party_id = ? " if party_id is not None else ""
    # Bind order follows the SQL text: issued-by and party filters
    # inside the first CTE, then as_of and terms in the ageing CTE.
    # Invoices issued after as_of did not exist yet and are excluded.
    params: tuple[object, ...] = (as_of, as_of, terms_days)
    if party_id is not None:
        params = (as_of, party_id, as_of, terms_days)
    row = store.query_one(
        "WITH open_inv AS ("
        "SELECT i.issued_on AS issued_on, "
        "i.total_cents - COALESCE(p.paid, 0) - COALESCE(c.credited, 0) AS owed "
        "FROM invoices i "
        "LEFT JOIN (SELECT invoice_id, SUM(allocated_cents) AS paid FROM payments "
        "WHERE status != 'reversed' GROUP BY invoice_id) p ON p.invoice_id = i.id "
        "LEFT JOIN (SELECT invoice_id, SUM(applied_cents) AS credited "
        "FROM credit_notes WHERE status IN ('partially_applied', 'applied') "
        "GROUP BY invoice_id) c ON c.invoice_id = i.id "
        f"WHERE i.status = 'issued' AND i.issued_on <= ? {party_clause}"
        "), aged AS ("
        "SELECT owed, CAST(julianday(?) - julianday(issued_on) - ? AS INTEGER) AS days "
        "FROM open_inv WHERE owed > 0) "
        "SELECT "
        "COALESCE(SUM(CASE WHEN days <= 0 THEN owed END), 0) AS current, "
        "COALESCE(SUM(CASE WHEN days BETWEEN 1 AND 30 THEN owed END), 0) AS b1_30, "
        "COALESCE(SUM(CASE WHEN days BETWEEN 31 AND 60 THEN owed END), 0) AS b31_60, "
        "COALESCE(SUM(CASE WHEN days BETWEEN 61 AND 90 THEN owed END), 0) AS b61_90, "
        "COALESCE(SUM(CASE WHEN days > 90 THEN owed END), 0) AS over_90, "
        "COALESCE(SUM(owed), 0) AS total FROM aged",
        params,
    )
    if row is None:
        return dict.fromkeys((*AGEING_BUCKETS, "total"), 0)
    return {
        "current": row_int(row, "current"),
        "1_30": row_int(row, "b1_30"),
        "31_60": row_int(row, "b31_60"),
        "61_90": row_int(row, "b61_90"),
        "over_90": row_int(row, "over_90"),
        "total": row_int(row, "total"),
    }
