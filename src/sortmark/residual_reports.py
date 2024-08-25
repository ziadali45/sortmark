"""Residual read models: cells, disposal cost, credits, targets.

Every aggregate is computed in SQL with bound parameters; no
report loads a whole table into Python to count it. Verdict
limits are bound from the logic constants so the SQL and the
Python rules cannot drift apart silently.
"""

from __future__ import annotations

from sortmark.records import row_int
from sortmark.residual import (
    FLARE_MARGINAL_METHANE_BP,
    FLARE_MARGINAL_TEMP_C,
    FLARE_MIN_METHANE_BP,
    FLARE_MIN_TEMP_C,
    FLARE_MIN_UPTIME_MINUTES,
    LEACHATE_AMMONIA_MAX_X10,
    LEACHATE_COD_MAX_MG_L,
    LEACHATE_PH_MAX_X10,
    LEACHATE_PH_MIN_X10,
)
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
    clause, params = _facility_clause(facility_id, "l.facility_id")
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
    clause, params = _facility_clause(facility_id, "l.facility_id")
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
    clause, params = _facility_clause(facility_id, "facility_id")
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


def leachate_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Leachate verdict counts across live samples, in SQL."""
    row = store.query_one(
        "SELECT COUNT(*) AS samples, "
        "COALESCE(SUM(CASE WHEN ph_x10 < ? OR ph_x10 > ? "
        "OR ammonia_mg_l_x10 > ? OR cod_mg_l > ? THEN 1 ELSE 0 END), 0) "
        "AS fail, "
        "COALESCE(SUM(CASE WHEN ph_x10 BETWEEN ? AND ? "
        "AND ammonia_mg_l_x10 <= ? AND cod_mg_l <= ? AND ("
        "ph_x10 <= ? + 3 OR ph_x10 >= ? - 3 "
        "OR ammonia_mg_l_x10 * 10 >= ? * 9 "
        "OR cod_mg_l * 10 >= ? * 9) THEN 1 ELSE 0 END), 0) "
        "AS marginal "
        "FROM leachate_samples WHERE status != 'void'",
        (
            LEACHATE_PH_MIN_X10,
            LEACHATE_PH_MAX_X10,
            LEACHATE_AMMONIA_MAX_X10,
            LEACHATE_COD_MAX_MG_L,
            LEACHATE_PH_MIN_X10,
            LEACHATE_PH_MAX_X10,
            LEACHATE_AMMONIA_MAX_X10,
            LEACHATE_COD_MAX_MG_L,
            LEACHATE_PH_MIN_X10,
            LEACHATE_PH_MAX_X10,
            LEACHATE_AMMONIA_MAX_X10,
            LEACHATE_COD_MAX_MG_L,
        ),
    )
    samples = _summary_int(row, "samples")
    fail = _summary_int(row, "fail")
    marginal = _summary_int(row, "marginal")
    return {
        "samples": samples,
        "pass": samples - fail - marginal,
        "marginal": marginal,
        "fail": fail,
    }


def flare_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Gas flare verdict counts and mean methane, in SQL."""
    row = store.query_one(
        "SELECT COUNT(*) AS readings, "
        "CAST(COALESCE(AVG(methane_bp), 0) AS INTEGER) AS avg_methane_bp, "
        "CAST(COALESCE(AVG(uptime_minutes), 0) AS INTEGER) "
        "AS avg_uptime_minutes, "
        "COALESCE(SUM(CASE WHEN flare_temp_c < ? OR methane_bp < ? "
        "THEN 1 ELSE 0 END), 0) AS fail, "
        "COALESCE(SUM(CASE WHEN flare_temp_c >= ? AND methane_bp >= ? AND ("
        "flare_temp_c < ? OR methane_bp < ? OR uptime_minutes < ?) "
        "THEN 1 ELSE 0 END), 0) AS marginal "
        "FROM gas_flare_readings WHERE status != 'void'",
        (
            FLARE_MIN_TEMP_C,
            FLARE_MIN_METHANE_BP,
            FLARE_MIN_TEMP_C,
            FLARE_MIN_METHANE_BP,
            FLARE_MARGINAL_TEMP_C,
            FLARE_MARGINAL_METHANE_BP,
            FLARE_MIN_UPTIME_MINUTES,
        ),
    )
    readings = _summary_int(row, "readings")
    fail = _summary_int(row, "fail")
    marginal = _summary_int(row, "marginal")
    return {
        "readings": readings,
        "pass": readings - fail - marginal,
        "marginal": marginal,
        "fail": fail,
        "avg_methane_bp": _summary_int(row, "avg_methane_bp"),
        "avg_uptime_minutes": _summary_int(row, "avg_uptime_minutes"),
    }


def residual_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined residual report: cells, cost, credits, verdicts."""
    require_date("on_date", on_date)
    totals = store.query_one(
        "SELECT "
        "(SELECT COALESCE(SUM(net_kg), 0) FROM disposal_loads "
        "WHERE status = 'accepted') AS accepted_kg, "
        "(SELECT COALESCE(SUM(total_cents), 0) FROM disposal_loads "
        "WHERE status = 'accepted') AS accepted_total_cents, "
        "(SELECT COALESCE(SUM(tax_cents), 0) FROM disposal_loads "
        "WHERE status = 'accepted') AS accepted_tax_cents, "
        "(SELECT COALESCE(SUM(value_cents), 0) FROM diversion_credits "
        "WHERE status = 'issued') AS outstanding_credit_cents, "
        "(SELECT COALESCE(SUM(capacity_kg - filled_kg), 0) "
        "FROM landfill_cells WHERE status IN ('open', 'filling')) "
        "AS remaining_capacity_kg"
    )
    return {
        "on_date": on_date,
        "accepted_kg": _summary_int(totals, "accepted_kg"),
        "accepted_total_cents": _summary_int(totals, "accepted_total_cents"),
        "accepted_tax_cents": _summary_int(totals, "accepted_tax_cents"),
        "outstanding_credit_cents": _summary_int(totals, "outstanding_credit_cents"),
        "remaining_capacity_kg": _summary_int(totals, "remaining_capacity_kg"),
        "cells": cell_standings(store, registry),
        "by_contractor": disposal_by_contractor(store, registry),
        "by_stream": disposal_by_stream(store, registry),
        "monthly": monthly_disposal(store, registry),
        "load_statuses": load_status_counts(store, registry),
        "credits": credit_summary(store, registry),
        "outstanding_credits": outstanding_credits(store, registry, on_date=on_date),
        "leachate": leachate_summary(store, registry),
        "flare": flare_summary(store, registry),
        "targets": target_standings(store, registry),
    }
