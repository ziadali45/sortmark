"""Timber read models: sources, lots, stock lots, shipments.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are read from the source rows themselves so the SQL
and the Python rules cannot drift apart silently.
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


def chip_lot_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live chip lots by fill share, fullest first."""
    return store.query(
        "SELECT id AS chip_lot_id, code, facility_id, source_id, status, "
        "capacity_g, stock_g, dry_g, moisture_bp, ash_bp, "
        "capacity_g - stock_g AS headroom_g, "
        "CASE WHEN capacity_g > 0 THEN stock_g * 10000 / capacity_g ELSE 0 END "
        "AS fill_bp, "
        "CASE WHEN stock_g = 0 THEN 'empty' "
        "WHEN stock_g = capacity_g THEN 'full' "
        "WHEN capacity_g > 0 AND stock_g * 10000 / capacity_g >= 9000 "
        "THEN 'near_full' ELSE 'filling' END AS standing, "
        "dry_g * (10000 - ash_bp) * 18 / 10000000 AS energy_mj "
        "FROM chip_lots WHERE status != 'closed' "
        "ORDER BY fill_bp DESC, code"
    )


def mulch_lot_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live mulch lots by fill share, fullest first."""
    return store.query(
        "SELECT id AS mulch_lot_id, code, facility_id, source_id, status, "
        "capacity_g, stock_g, dry_g, moisture_bp, colour, "
        "capacity_g - stock_g AS headroom_g, "
        "CASE WHEN capacity_g > 0 THEN stock_g * 10000 / capacity_g ELSE 0 END "
        "AS fill_bp, "
        "CASE WHEN stock_g = 0 THEN 'empty' "
        "WHEN stock_g = capacity_g THEN 'full' "
        "WHEN capacity_g > 0 AND stock_g * 10000 / capacity_g >= 9000 "
        "THEN 'near_full' ELSE 'filling' END AS standing "
        "FROM mulch_lots WHERE status != 'closed' "
        "ORDER BY fill_bp DESC, code"
    )


def lots_by_source(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Inbound lot weight and acceptance grouped by timber source."""
    clause, params = _facility_clause(facility_id, "l.facility_id")
    return store.query(
        "SELECT s.id AS source_id, s.code, s.label, s.source_kind, "
        "s.max_grade_band, s.status, s.moisture_limit_bp, "
        "s.target_moisture_bp, s.base_price_cents_per_tonne, "
        "COUNT(l.id) AS lots, COALESCE(SUM(l.net_g), 0) AS net_g, "
        "COALESCE(SUM(l.dry_g), 0) AS dry_g, "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "THEN l.net_g ELSE 0 END), 0) AS accepted_g, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN l.net_g ELSE 0 END), 0) "
        "AS rejected_g, "
        "CAST(COALESCE(AVG(l.moisture_bp), 0) AS INTEGER) AS avg_moisture_bp, "
        "COALESCE(SUM(l.moisture_bp > s.moisture_limit_bp), 0) AS over_limit_lots, "
        "COALESCE(SUM(l.grade_band = 'clean'), 0) AS clean_lots, "
        "COALESCE(SUM(l.grade_band = 'painted'), 0) AS painted_lots, "
        "COALESCE(SUM(l.grade_band = 'treated'), 0) AS treated_lots "
        "FROM timber_sources s "
        "LEFT JOIN timber_lots l ON l.source_id = s.id "
        f"{clause} "
        "GROUP BY s.id, s.code, s.label, s.source_kind, s.max_grade_band, "
        "s.status, s.moisture_limit_bp, s.target_moisture_bp, "
        "s.base_price_cents_per_tonne "
        "ORDER BY net_g DESC, s.code",
        params,
    )


def contamination_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Check counts and average measured shares, in SQL."""
    row = store.query_one(
        "SELECT COUNT(*) AS checks, "
        "CAST(COALESCE(AVG(moisture_bp), 0) AS INTEGER) AS avg_moisture_bp, "
        "COALESCE(MAX(moisture_bp), 0) AS max_moisture_bp, "
        "CAST(COALESCE(AVG(contamination_bp), 0) AS INTEGER) "
        "AS avg_contamination_bp, "
        "COALESCE(MAX(contamination_bp), 0) AS max_contamination_bp, "
        "COALESCE(SUM(lot_id IS NOT NULL), 0) AS lot_checks, "
        "COALESCE(SUM(chip_lot_id IS NOT NULL), 0) AS chip_lot_checks "
        "FROM contamination_checks WHERE status != 'void'"
    )
    return {
        "checks": _summary_int(row, "checks"),
        "avg_moisture_bp": _summary_int(row, "avg_moisture_bp"),
        "max_moisture_bp": _summary_int(row, "max_moisture_bp"),
        "avg_contamination_bp": _summary_int(row, "avg_contamination_bp"),
        "max_contamination_bp": _summary_int(row, "max_contamination_bp"),
        "lot_checks": _summary_int(row, "lot_checks"),
        "chip_lot_checks": _summary_int(row, "chip_lot_checks"),
    }


def lot_status_totals(store: Store) -> list[dict[str, object]]:
    """Timber lots by status through the shared allowlisted helper."""
    return status_totals(store, "timber_lots", "lots", (("net_g", "net_g"), ("dry_g", "dry_g")))


def shipment_status_totals(store: Store) -> list[dict[str, object]]:
    """Biomass shipments by status through the shared helper."""
    return status_totals(
        store,
        "biomass_shipments",
        "shipments",
        (("net_g", "net_g"), ("net_cents", "net_cents")),
    )


def monthly_shipments(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Live shipments by month and product: weight, energy, value."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT substr(shipped_on, 1, 7) AS month, product, "
        "COUNT(*) AS shipments, SUM(net_g) AS net_g, "
        "SUM(billable_g) AS billable_g, SUM(dry_g) AS dry_g, "
        "SUM(energy_mj) AS energy_mj, SUM(gross_cents) AS gross_cents, "
        "SUM(deduction_cents) AS deduction_cents, SUM(haul_cents) AS haul_cents, "
        "SUM(net_cents) AS net_cents, "
        "CASE WHEN SUM(billable_g) > 0 "
        "THEN SUM(net_cents) * 1000000 / SUM(billable_g) ELSE 0 END "
        "AS net_cents_per_tonne "
        "FROM biomass_shipments WHERE status IN ('dispatched', 'delivered') "
        f"{clause} GROUP BY month, product ORDER BY month, product",
        params,
    )


def target_standings(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Targets with live attainment from accepted lots in period."""
    clause, params = _facility_clause(facility_id, "t.facility_id")
    return store.query(
        "SELECT t.id AS target_id, t.code, t.label, t.facility_id, "
        "t.starts_on, t.ends_on, t.target_g, t.status, "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "AND l.received_on BETWEEN t.starts_on AND t.ends_on "
        "THEN l.net_g ELSE 0 END), 0) AS achieved_g, "
        "CASE WHEN t.target_g > 0 THEN "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "AND l.received_on BETWEEN t.starts_on AND t.ends_on "
        "THEN l.net_g ELSE 0 END), 0) * 10000 / t.target_g ELSE 0 END "
        "AS attainment_bp, "
        "CASE WHEN t.target_g > 0 AND "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "AND l.received_on BETWEEN t.starts_on AND t.ends_on "
        "THEN l.net_g ELSE 0 END), 0) * 10000 / t.target_g >= 10000 "
        "THEN 'met' WHEN t.target_g > 0 AND "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "AND l.received_on BETWEEN t.starts_on AND t.ends_on "
        "THEN l.net_g ELSE 0 END), 0) * 10000 / t.target_g >= 8000 "
        "THEN 'on_track' WHEN t.target_g > 0 AND "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'chipped') "
        "AND l.received_on BETWEEN t.starts_on AND t.ends_on "
        "THEN l.net_g ELSE 0 END), 0) * 10000 / t.target_g >= 5000 "
        "THEN 'behind' ELSE 'at_risk' END AS standing "
        "FROM timber_targets t "
        "LEFT JOIN timber_lots l ON l.facility_id = t.facility_id "
        f"WHERE 1 = 1 {clause} "
        "GROUP BY t.id, t.code, t.label, t.facility_id, t.starts_on, "
        "t.ends_on, t.target_g, t.status "
        "ORDER BY t.starts_on, t.code",
        params,
    )


def timber_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined timber report: lots, stock, shipments, targets."""
    require_date("on_date", on_date)
    totals = store.query_one(
        "SELECT "
        "(SELECT COALESCE(SUM(stock_g), 0) FROM chip_lots "
        "WHERE status != 'closed') AS chip_stock_g, "
        "(SELECT COALESCE(SUM(dry_g), 0) FROM chip_lots "
        "WHERE status != 'closed') AS chip_dry_g, "
        "(SELECT COALESCE(SUM(stock_g), 0) FROM mulch_lots "
        "WHERE status != 'closed') AS mulch_stock_g, "
        "(SELECT COALESCE(SUM(dry_g), 0) FROM mulch_lots "
        "WHERE status != 'closed') AS mulch_dry_g, "
        "(SELECT COALESCE(SUM(net_g), 0) FROM timber_lots "
        "WHERE status IN ('accepted', 'chipped')) AS accepted_g, "
        "(SELECT COALESCE(SUM(net_g), 0) FROM biomass_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_g, "
        "(SELECT COALESCE(SUM(energy_mj), 0) FROM biomass_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_energy_mj, "
        "(SELECT COALESCE(SUM(net_cents), 0) FROM biomass_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_net_cents"
    )
    return {
        "on_date": on_date,
        "chip_stock_g": _summary_int(totals, "chip_stock_g"),
        "chip_dry_g": _summary_int(totals, "chip_dry_g"),
        "mulch_stock_g": _summary_int(totals, "mulch_stock_g"),
        "mulch_dry_g": _summary_int(totals, "mulch_dry_g"),
        "accepted_g": _summary_int(totals, "accepted_g"),
        "shipped_g": _summary_int(totals, "shipped_g"),
        "shipped_energy_mj": _summary_int(totals, "shipped_energy_mj"),
        "shipped_net_cents": _summary_int(totals, "shipped_net_cents"),
        "chip_lots": chip_lot_standings(store, registry),
        "mulch_lots": mulch_lot_standings(store, registry),
        "by_source": lots_by_source(store, registry),
        "contamination": contamination_summary(store, registry),
        "lot_statuses": lot_status_totals(store),
        "shipment_statuses": shipment_status_totals(store),
        "monthly_shipments": monthly_shipments(store, registry),
        "targets": target_standings(store, registry),
    }
