"""Glass cullet read models: bunkers, sources, sorting, shipments.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are bound from the rule constants so the SQL and the
Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
