"""Residual read models: cells, disposal cost, credits, targets.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are bound from the logic constants so the SQL and the
Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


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


def monthly_disposal(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Accepted disposal by month: weight, tax and total cost."""
    clause = "AND facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT substr(dispatched_on, 1, 7) AS month, COUNT(*) AS loads, "
        "SUM(net_kg) AS net_kg, SUM(gate_fee_cents) AS gate_fee_cents, "
        "SUM(haul_cents) AS haul_cents, SUM(tax_cents) AS tax_cents, "
        "SUM(surcharge_cents) AS surcharge_cents, "
        "SUM(total_cents) AS total_cents, "
        "CASE WHEN SUM(net_kg) > 0 "
        "THEN SUM(total_cents) * 1000 / SUM(net_kg) ELSE 0 END "
        "AS cost_cents_per_tonne "
        "FROM disposal_loads WHERE status = 'accepted' "
        f"{clause} GROUP BY month ORDER BY month",
        params,
    )


def load_status_counts(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Disposal loads by status with weight and priced total."""
    return store.query(
        "SELECT status, COUNT(*) AS loads, "
        "COALESCE(SUM(net_kg), 0) AS net_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM disposal_loads GROUP BY status ORDER BY status"
    )


def credit_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Diversion credits by scheme and status with stored value."""
    return store.query(
        "SELECT scheme, status, COUNT(*) AS credits, "
        "SUM(diverted_kg) AS diverted_kg, SUM(value_cents) AS value_cents, "
        "MIN(expires_on) AS earliest_expiry "
        "FROM diversion_credits GROUP BY scheme, status "
        "ORDER BY scheme, status"
    )


def outstanding_credits(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Issued credits still redeemable, soonest expiry first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT id AS credit_id, code, facility_id, stream_id, scheme, "
        "credited_on, diverted_kg, rate_cents_per_tonne, value_cents, "
        "expires_on, "
        "CASE WHEN expires_on = '' THEN '' "
        "WHEN expires_on < ? THEN 'overdue' ELSE 'live' END AS standing "
        "FROM diversion_credits WHERE status = 'issued' "
        "ORDER BY expires_on = '', expires_on, code",
        (on_date,),
    )


def target_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Diversion targets with achieved rate against each goal."""
    return store.query(
        "SELECT id AS target_id, code, facility_id, period_start, "
        "period_days, target_bp, inbound_kg, diverted_kg, status, "
        "CASE WHEN inbound_kg > 0 "
        "THEN diverted_kg * 10000 / inbound_kg ELSE 0 END AS diversion_bp, "
        "CASE WHEN inbound_kg > 0 "
        "THEN diverted_kg * 10000 / inbound_kg - target_bp "
        "ELSE -target_bp END AS gap_bp "
        "FROM diversion_targets ORDER BY period_start, code"
    )
