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
