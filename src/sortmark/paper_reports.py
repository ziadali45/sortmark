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
