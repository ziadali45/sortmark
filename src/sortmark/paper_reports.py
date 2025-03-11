"""Paper read models: grades, bales, fibre lots, shipments.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are read from the grade rows themselves so the SQL and
the Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.records import summary_int as _summary_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


def _facility_clause(facility_id: int | None, column: str) -> tuple[str, tuple[object, ...]]:
    """Optional facility filter clause with its bound parameter."""
    if facility_id is None:
        return "", ()
    return f"AND {column} = ?", (facility_id,)


def fibre_lot_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live fibre lots by fill share, fullest first."""
    return store.query(
        "SELECT id AS fibre_lot_id, code, facility_id, grade_id, status, "
        "capacity_g, stock_g, dry_g, moisture_bp, brightness_bp, "
        "capacity_g - stock_g AS headroom_g, "
        "CASE WHEN capacity_g > 0 THEN stock_g * 10000 / capacity_g ELSE 0 END "
        "AS fill_bp, "
        "CASE WHEN stock_g = 0 THEN 'empty' "
        "WHEN stock_g = capacity_g THEN 'full' "
        "WHEN capacity_g > 0 AND stock_g * 10000 / capacity_g >= 9000 "
        "THEN 'near_full' ELSE 'filling' END AS standing "
        "FROM fibre_lots WHERE status != 'closed' "
        "ORDER BY fill_bp DESC, code"
    )


def bales_by_grade(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Inbound bale weight and acceptance grouped by paper grade."""
    clause, params = _facility_clause(facility_id, "b.facility_id")
    return store.query(
        "SELECT g.id AS grade_id, g.code, g.label, g.family, g.status, "
        "g.moisture_limit_bp, g.target_moisture_bp, "
        "g.base_price_cents_per_tonne, "
        "COUNT(b.id) AS bales, COALESCE(SUM(b.net_g), 0) AS net_g, "
        "COALESCE(SUM(b.dry_g), 0) AS dry_g, "
        "COALESCE(SUM(CASE WHEN b.status IN ('accepted', 'pulped') "
        "THEN b.net_g ELSE 0 END), 0) AS accepted_g, "
        "COALESCE(SUM(CASE WHEN b.status = 'rejected' THEN b.net_g ELSE 0 END), 0) "
        "AS rejected_g, "
        "CAST(COALESCE(AVG(b.moisture_bp), 0) AS INTEGER) AS avg_moisture_bp, "
        "COALESCE(SUM(b.moisture_bp > g.moisture_limit_bp), 0) AS over_limit_bales "
        "FROM paper_grades g "
        "LEFT JOIN paper_bales b ON b.grade_id = g.id "
        f"{clause} "
        "GROUP BY g.id, g.code, g.label, g.family, g.status, "
        "g.moisture_limit_bp, g.target_moisture_bp, g.base_price_cents_per_tonne "
        "ORDER BY net_g DESC, g.code",
        params,
    )


def moisture_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Moisture test counts and average measured moisture, in SQL."""
    row = store.query_one(
        "SELECT COUNT(*) AS tests, "
        "CAST(COALESCE(AVG(moisture_bp), 0) AS INTEGER) AS avg_moisture_bp, "
        "COALESCE(MAX(moisture_bp), 0) AS max_moisture_bp, "
        "COALESCE(SUM(bale_id IS NOT NULL), 0) AS bale_tests, "
        "COALESCE(SUM(fibre_lot_id IS NOT NULL), 0) AS fibre_lot_tests "
        "FROM moisture_tests WHERE status != 'void'"
    )
    return {
        "tests": _summary_int(row, "tests"),
        "avg_moisture_bp": _summary_int(row, "avg_moisture_bp"),
        "max_moisture_bp": _summary_int(row, "max_moisture_bp"),
        "bale_tests": _summary_int(row, "bale_tests"),
        "fibre_lot_tests": _summary_int(row, "fibre_lot_tests"),
    }


def bale_status_totals(store: Store) -> list[dict[str, object]]:
    """Paper bales by status through the shared allowlisted helper."""
    return status_totals(store, "paper_bales", "bales", (("net_g", "net_g"), ("dry_g", "dry_g")))


def shipment_status_totals(store: Store) -> list[dict[str, object]]:
    """Paper shipments by status through the shared helper."""
    return status_totals(
        store,
        "paper_shipments",
        "shipments",
        (("net_g", "net_g"), ("net_cents", "net_cents")),
    )


def repulp_yield_by_grade(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Repulp yield and loss grouped by the fibre lot grade."""
    clause, params = _facility_clause(facility_id, "r.facility_id")
    return store.query(
        "SELECT g.code AS grade_code, g.family, COUNT(*) AS runs, "
        "SUM(r.input_g) AS input_g, SUM(r.fibre_g) AS fibre_g, "
        "SUM(r.reject_g) AS reject_g, SUM(r.loss_g) AS loss_g, "
        "CASE WHEN SUM(r.input_g) > 0 "
        "THEN SUM(r.fibre_g) * 10000 / SUM(r.input_g) ELSE 0 END AS yield_bp, "
        "CASE WHEN SUM(r.input_g) > 0 "
        "THEN (SUM(r.reject_g) + SUM(r.loss_g)) * 10000 / SUM(r.input_g) "
        "ELSE 0 END AS loss_bp "
        "FROM repulp_runs r "
        "JOIN fibre_lots l ON l.id = r.fibre_lot_id "
        "JOIN paper_grades g ON g.id = l.grade_id "
        f"WHERE r.status = 'completed' {clause} "
        "GROUP BY g.code, g.family ORDER BY g.code",
        params,
    )


def monthly_shipments(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Live paper shipments by month: billable weight and value."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT substr(shipped_on, 1, 7) AS month, COUNT(*) AS shipments, "
        "SUM(net_g) AS net_g, SUM(billable_g) AS billable_g, "
        "SUM(dry_g) AS dry_g, SUM(gross_cents) AS gross_cents, "
        "SUM(deduction_cents) AS deduction_cents, SUM(haul_cents) AS haul_cents, "
        "SUM(net_cents) AS net_cents, "
        "CASE WHEN SUM(billable_g) > 0 "
        "THEN SUM(net_cents) * 1000000 / SUM(billable_g) ELSE 0 END "
        "AS net_cents_per_tonne "
        "FROM paper_shipments WHERE status IN ('dispatched', 'delivered') "
        f"{clause} GROUP BY month ORDER BY month",
        params,
    )


def reject_summary(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Reject loads by destination: weight and disposal cost."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT destination, status, COUNT(*) AS loads, SUM(net_g) AS net_g, "
        "SUM(disposal_cents) AS disposal_cents, "
        "CAST(COALESCE(AVG(moisture_bp), 0) AS INTEGER) AS avg_moisture_bp "
        "FROM reject_loads WHERE status != 'void' "
        f"{clause} GROUP BY destination, status ORDER BY destination, status",
        params,
    )


def paper_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined paper report: bales, fibre, repulp, shipments."""
    require_date("on_date", on_date)
    totals = store.query_one(
        "SELECT "
        "(SELECT COALESCE(SUM(stock_g), 0) FROM fibre_lots "
        "WHERE status != 'closed') AS fibre_stock_g, "
        "(SELECT COALESCE(SUM(dry_g), 0) FROM fibre_lots "
        "WHERE status != 'closed') AS fibre_dry_g, "
        "(SELECT COALESCE(SUM(net_g), 0) FROM paper_bales "
        "WHERE status IN ('accepted', 'pulped')) AS accepted_g, "
        "(SELECT COALESCE(SUM(fibre_g), 0) FROM repulp_runs "
        "WHERE status = 'completed') AS repulped_fibre_g, "
        "(SELECT COALESCE(SUM(reject_g), 0) FROM repulp_runs "
        "WHERE status = 'completed') AS repulped_reject_g, "
        "(SELECT COALESCE(SUM(net_g), 0) FROM paper_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_g, "
        "(SELECT COALESCE(SUM(net_cents), 0) FROM paper_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_net_cents, "
        "(SELECT COALESCE(SUM(disposal_cents), 0) FROM reject_loads "
        "WHERE status = 'pending') AS pending_disposal_cents"
    )
    return {
        "on_date": on_date,
        "fibre_stock_g": _summary_int(totals, "fibre_stock_g"),
        "fibre_dry_g": _summary_int(totals, "fibre_dry_g"),
        "accepted_g": _summary_int(totals, "accepted_g"),
        "repulped_fibre_g": _summary_int(totals, "repulped_fibre_g"),
        "repulped_reject_g": _summary_int(totals, "repulped_reject_g"),
        "shipped_g": _summary_int(totals, "shipped_g"),
        "shipped_net_cents": _summary_int(totals, "shipped_net_cents"),
        "pending_disposal_cents": _summary_int(totals, "pending_disposal_cents"),
        "fibre_lots": fibre_lot_standings(store, registry),
        "by_grade": bales_by_grade(store, registry),
        "moisture": moisture_summary(store, registry),
        "bale_statuses": bale_status_totals(store),
        "shipment_statuses": shipment_status_totals(store),
        "repulp_yield": repulp_yield_by_grade(store, registry),
        "monthly_shipments": monthly_shipments(store, registry),
        "rejects": reject_summary(store, registry),
    }
