"""Glass cullet read models: bunkers, sources, sorting, shipments.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are bound from the rule constants so the SQL and the
Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.glass import GRADE_LIMITS_BP, MOISTURE_LIMIT_BP, MOISTURE_MARGINAL_BP
from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


def _summary_int(row: dict[str, object] | None, field: str) -> int:
    """One aggregate column as an int; a missing row reads zero."""
    return row_int(row, field) if row is not None else 0


def _facility_clause(facility_id: int | None, column: str) -> tuple[str, tuple[object, ...]]:
    """Optional facility filter clause with its bound parameter."""
    if facility_id is None:
        return "", ()
    return f"AND {column} = ?", (facility_id,)


def bunker_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live bunkers by fill share, fullest first."""
    return store.query(
        "SELECT id AS bunker_id, code, label, facility_id, colour, status, "
        "capacity_kg, stock_kg, capacity_kg - stock_kg AS headroom_kg, "
        "CASE WHEN capacity_kg > 0 THEN stock_kg * 10000 / capacity_kg ELSE 0 END "
        "AS fill_bp, "
        "CASE WHEN stock_kg = 0 THEN 'empty' "
        "WHEN stock_kg = capacity_kg THEN 'full' "
        "WHEN capacity_kg > 0 AND stock_kg * 10000 / capacity_kg >= 9000 "
        "THEN 'near_full' ELSE 'filling' END AS standing "
        "FROM cullet_bunkers WHERE status != 'closed' "
        "ORDER BY fill_bp DESC, code"
    )


def lots_by_source(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Inbound lot weight and acceptance grouped by cullet source."""
    clause, params = _facility_clause(facility_id, "l.facility_id")
    return store.query(
        "SELECT s.id AS source_id, s.code, s.label, s.kind, s.colour, s.status, "
        "s.contamination_limit_bp, s.purchase_cents_per_tonne, "
        "COUNT(l.id) AS lots, COALESCE(SUM(l.net_kg), 0) AS net_kg, "
        "COALESCE(SUM(CASE WHEN l.status IN ('accepted', 'processed') "
        "THEN l.net_kg ELSE 0 END), 0) AS accepted_kg, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN l.net_kg ELSE 0 END), 0) "
        "AS rejected_kg, "
        "COALESCE(SUM(l.processed_kg), 0) AS processed_kg, "
        "CAST(COALESCE(AVG(l.contamination_bp), 0) AS INTEGER) "
        "AS avg_contamination_bp, "
        "COALESCE(SUM(l.contamination_bp > s.contamination_limit_bp), 0) "
        "AS over_limit_lots "
        "FROM cullet_sources s "
        "LEFT JOIN cullet_lots l ON l.source_id = s.id "
        f"{clause} "
        "GROUP BY s.id, s.code, s.label, s.kind, s.colour, s.status, "
        "s.contamination_limit_bp, s.purchase_cents_per_tonne "
        "ORDER BY net_kg DESC, s.code",
        params,
    )


def colour_mix_totals(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Accepted inbound colour weights, share-weighted in SQL."""
    row = store.query_one(
        "SELECT COUNT(*) AS lots, COALESCE(SUM(net_kg), 0) AS net_kg, "
        "COALESCE(SUM(net_kg * clear_bp) / 10000, 0) AS clear_kg, "
        "COALESCE(SUM(net_kg * green_bp) / 10000, 0) AS green_kg, "
        "COALESCE(SUM(net_kg * amber_bp) / 10000, 0) AS amber_kg, "
        "COALESCE(SUM(net_kg * other_bp) / 10000, 0) AS other_kg "
        "FROM cullet_lots WHERE status IN ('accepted', 'processed')"
    )
    return {
        "lots": _summary_int(row, "lots"),
        "net_kg": _summary_int(row, "net_kg"),
        "clear_kg": _summary_int(row, "clear_kg"),
        "green_kg": _summary_int(row, "green_kg"),
        "amber_kg": _summary_int(row, "amber_kg"),
        "other_kg": _summary_int(row, "other_kg"),
    }


def sort_yield_by_colour(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Optical sorter yield and purity grouped by target colour."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT target_colour, COUNT(*) AS runs, SUM(input_kg) AS input_kg, "
        "SUM(accepted_kg) AS accepted_kg, SUM(reject_kg) AS reject_kg, "
        "SUM(fines_kg) AS fines_kg, "
        "CASE WHEN SUM(input_kg) > 0 "
        "THEN SUM(accepted_kg) * 10000 / SUM(input_kg) ELSE 0 END AS yield_bp, "
        "CAST(COALESCE(AVG(purity_bp), 0) AS INTEGER) AS avg_purity_bp "
        "FROM colour_sort_runs WHERE status = 'completed' "
        f"{clause} GROUP BY target_colour ORDER BY target_colour",
        params,
    )


def lot_status_totals(store: Store) -> list[dict[str, object]]:
    """Cullet lots by status through the shared allowlisted helper."""
    return status_totals(
        store, "cullet_lots", "lots", (("net_kg", "net_kg"), ("processed_kg", "processed_kg"))
    )


def shipment_status_totals(store: Store) -> list[dict[str, object]]:
    """Cullet shipments by status through the shared helper."""
    return status_totals(
        store,
        "cullet_shipments",
        "shipments",
        (("net_kg", "net_kg"), ("net_cents", "net_cents")),
    )


def monthly_shipments(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Live cullet shipments by month: weight and net value."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT substr(shipped_on, 1, 7) AS month, COUNT(*) AS shipments, "
        "SUM(net_kg) AS net_kg, SUM(gross_cents) AS gross_cents, "
        "SUM(deduction_cents) AS deduction_cents, SUM(haul_cents) AS haul_cents, "
        "SUM(net_cents) AS net_cents, "
        "CASE WHEN SUM(net_kg) > 0 "
        "THEN SUM(net_cents) * 1000 / SUM(net_kg) ELSE 0 END "
        "AS net_cents_per_tonne "
        "FROM cullet_shipments WHERE status IN ('dispatched', 'delivered') "
        f"{clause} GROUP BY month ORDER BY month",
        params,
    )


def feed_by_grade(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Furnace feed weight and virgin displacement by grade."""
    clause, params = _facility_clause(facility_id, "facility_id")
    return store.query(
        "SELECT grade, COUNT(*) AS batches, SUM(net_kg) AS net_kg, "
        "SUM(net_kg * cullet_share_bp) / 10000 AS virgin_displaced_kg, "
        "CAST(COALESCE(AVG(cullet_share_bp), 0) AS INTEGER) "
        "AS avg_cullet_share_bp "
        "FROM furnace_feed_batches WHERE status = 'fed' "
        f"{clause} GROUP BY grade ORDER BY grade",
        params,
    )


def _grade_limit_case(index: int) -> tuple[str, tuple[object, ...]]:
    """SQL CASE picking one grade limit column, values bound."""
    grades = ("flint", "green_container", "amber_container", "mixed_melt", "aggregate")
    whens = " ".join(f"WHEN grade = '{grade}' THEN ?" for grade in grades)
    params = tuple(GRADE_LIMITS_BP[grade][index] for grade in grades)
    return f"CASE {whens} ELSE 0 END", params


def check_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Cullet check verdict counts across live checks, in SQL."""
    total_case, total_params = _grade_limit_case(0)
    ceramic_case, ceramic_params = _grade_limit_case(1)
    metal_case, metal_params = _grade_limit_case(2)
    fail = (
        f"ceramic_bp > ({ceramic_case}) OR metal_bp > ({metal_case}) "
        f"OR ceramic_bp + metal_bp + organic_bp > ({total_case}) "
        "OR moisture_bp > ?"
    )
    marginal = (
        f"ceramic_bp * 5 >= ({ceramic_case}) * 4 "
        f"OR metal_bp * 5 >= ({metal_case}) * 4 "
        f"OR (ceramic_bp + metal_bp + organic_bp) * 5 >= ({total_case}) * 4 "
        "OR moisture_bp >= ?"
    )
    row = store.query_one(
        "SELECT COUNT(*) AS checks, "
        f"COALESCE(SUM(CASE WHEN {fail} THEN 1 ELSE 0 END), 0) AS fail, "
        f"COALESCE(SUM(CASE WHEN NOT ({fail}) AND ({marginal}) "
        "THEN 1 ELSE 0 END), 0) AS marginal "
        "FROM cullet_checks WHERE status != 'void'",
        (
            *ceramic_params,
            *metal_params,
            *total_params,
            MOISTURE_LIMIT_BP,
            *ceramic_params,
            *metal_params,
            *total_params,
            MOISTURE_LIMIT_BP,
            *ceramic_params,
            *metal_params,
            *total_params,
            MOISTURE_MARGINAL_BP,
        ),
    )
    checks = _summary_int(row, "checks")
    fail_count = _summary_int(row, "fail")
    marginal_count = _summary_int(row, "marginal")
    return {
        "checks": checks,
        "pass": checks - fail_count - marginal_count,
        "marginal": marginal_count,
        "fail": fail_count,
    }


def target_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Glass targets with achieved recovery against each goal."""
    return store.query(
        "SELECT id AS target_id, code, facility_id, period_start, "
        "period_days, target_bp, inbound_kg, recovered_kg, status, "
        "CASE WHEN inbound_kg > 0 "
        "THEN recovered_kg * 10000 / inbound_kg ELSE 0 END AS recovery_bp, "
        "CASE WHEN inbound_kg > 0 "
        "THEN recovered_kg * 10000 / inbound_kg - target_bp "
        "ELSE -target_bp END AS gap_bp "
        "FROM glass_targets ORDER BY period_start, code"
    )


def glass_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined glass report: stock, sorting, shipments, targets."""
    require_date("on_date", on_date)
    totals = store.query_one(
        "SELECT "
        "(SELECT COALESCE(SUM(stock_kg), 0) FROM cullet_bunkers "
        "WHERE status != 'closed') AS bunker_stock_kg, "
        "(SELECT COALESCE(SUM(capacity_kg - stock_kg), 0) "
        "FROM cullet_bunkers WHERE status = 'open') AS bunker_headroom_kg, "
        "(SELECT COALESCE(SUM(net_kg), 0) FROM cullet_lots "
        "WHERE status IN ('accepted', 'processed')) AS accepted_kg, "
        "(SELECT COALESCE(SUM(accepted_kg), 0) FROM colour_sort_runs "
        "WHERE status = 'completed') AS sorted_kg, "
        "(SELECT COALESCE(SUM(net_kg), 0) FROM furnace_feed_batches "
        "WHERE status = 'fed') AS fed_kg, "
        "(SELECT COALESCE(SUM(net_kg), 0) FROM cullet_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_kg, "
        "(SELECT COALESCE(SUM(net_cents), 0) FROM cullet_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS shipped_net_cents, "
        "(SELECT COALESCE(SUM(deduction_cents), 0) FROM cullet_shipments "
        "WHERE status IN ('dispatched', 'delivered')) AS deduction_cents"
    )
    return {
        "on_date": on_date,
        "bunker_stock_kg": _summary_int(totals, "bunker_stock_kg"),
        "bunker_headroom_kg": _summary_int(totals, "bunker_headroom_kg"),
        "accepted_kg": _summary_int(totals, "accepted_kg"),
        "sorted_kg": _summary_int(totals, "sorted_kg"),
        "fed_kg": _summary_int(totals, "fed_kg"),
        "shipped_kg": _summary_int(totals, "shipped_kg"),
        "shipped_net_cents": _summary_int(totals, "shipped_net_cents"),
        "deduction_cents": _summary_int(totals, "deduction_cents"),
        "bunkers": bunker_standings(store, registry),
        "by_source": lots_by_source(store, registry),
        "colour_mix": colour_mix_totals(store, registry),
        "sort_yield": sort_yield_by_colour(store, registry),
        "lot_statuses": lot_status_totals(store),
        "shipment_statuses": shipment_status_totals(store),
        "monthly_shipments": monthly_shipments(store, registry),
        "feed_by_grade": feed_by_grade(store, registry),
        "checks": check_summary(store, registry),
        "targets": target_standings(store, registry),
    }
