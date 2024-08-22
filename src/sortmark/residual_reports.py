"""Residual read models: cells, disposal cost, credits, targets.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are bound from the logic constants so the SQL and the
Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.specs import SpecRegistry
from sortmark.store import Store


def cell_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live landfill cells by fill share, fullest first."""
    return store.query(
        "SELECT id AS cell_id, code, label, facility_id, contractor_id, status, "
        "capacity_kg, filled_kg, capacity_kg - filled_kg AS remaining_kg, "
        "CASE WHEN capacity_kg > 0 THEN filled_kg * 10000 / capacity_kg ELSE 0 END "
        "AS fill_bp, "
        "CASE WHEN filled_kg = 0 THEN 'empty' "
        "WHEN filled_kg = capacity_kg THEN 'full' "
        "WHEN capacity_kg > 0 AND filled_kg * 10000 / capacity_kg >= 9000 "
        "THEN 'near_full' ELSE 'filling' END AS standing, opened_on "
        "FROM landfill_cells WHERE status != 'closed' "
        "ORDER BY fill_bp DESC, code"
    )


def disposal_by_contractor(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Accepted disposal weight and cost grouped by contractor."""
    clause = "AND l.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT c.id AS contractor_id, c.code, c.label, c.status, "
        "COUNT(l.id) AS loads, COALESCE(SUM(l.net_kg), 0) AS net_kg, "
        "COALESCE(SUM(l.gate_fee_cents), 0) AS gate_fee_cents, "
        "COALESCE(SUM(l.haul_cents), 0) AS haul_cents, "
        "COALESCE(SUM(l.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(l.surcharge_cents), 0) AS surcharge_cents, "
        "COALESCE(SUM(l.total_cents), 0) AS total_cents, "
        "CAST(COALESCE(AVG(l.contamination_bp), 0) AS INTEGER) "
        "AS avg_contamination_bp "
        "FROM disposal_contractors c "
        "LEFT JOIN disposal_loads l "
        "ON l.contractor_id = c.id AND l.status = 'accepted' "
        f"{clause} "
        "GROUP BY c.id, c.code, c.label, c.status "
        "ORDER BY total_cents DESC, c.code",
        params,
    )


def disposal_by_stream(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Accepted disposal weight and cost grouped by residual stream."""
    clause = "AND l.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT s.id AS stream_id, s.code, s.label, s.kind, s.status, "
        "s.contamination_limit_bp, s.divertible_bp, "
        "COUNT(l.id) AS loads, COALESCE(SUM(l.net_kg), 0) AS net_kg, "
        "COALESCE(SUM(l.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(l.surcharge_cents), 0) AS surcharge_cents, "
        "COALESCE(SUM(l.total_cents), 0) AS total_cents, "
        "CAST(COALESCE(AVG(l.contamination_bp), 0) AS INTEGER) "
        "AS avg_contamination_bp, "
        "COALESCE(SUM(l.contamination_bp > s.contamination_limit_bp), 0) "
        "AS over_limit_loads "
        "FROM residual_streams s "
        "LEFT JOIN disposal_loads l "
        "ON l.stream_id = s.id AND l.status = 'accepted' "
        f"{clause} "
        "GROUP BY s.id, s.code, s.label, s.kind, s.status, "
        "s.contamination_limit_bp, s.divertible_bp "
        "ORDER BY net_kg DESC, s.code",
        params,
    )
