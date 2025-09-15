"""Carbon target, verification and factor read models.

Split from :mod:`sortmark.carbon_reports`, which re-exports
these names. Aggregation happens in SQL; per-row figures are
derived from those exact aggregates through the shared
arithmetic in :mod:`sortmark.carbon`.
"""

from __future__ import annotations

from sortmark.carbon import target_progress_bp, target_standing
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def grouped_rows(
    store: Store, sql: str, fields: tuple[str, ...], text_fields: tuple[str, ...]
) -> list[dict[str, object]]:
    """Shape a SQL GROUP BY result into typed report rows.

    Grouped aggregates come back as untyped dicts; this spells
    the text/integer conversion once for every grouped report
    instead of a comprehension per query.
    """
    return [
        {
            field: str(row[field]) if field in text_fields else row_int(row, field)
            for field in fields
        }
        for row in store.query(sql)
    ]


def target_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Carbon targets with progress against each ceiling."""
    rows = store.query(
        "SELECT id, code, facility_id, label, base_year, base_kg, target_year, "
        "reduction_bp, target_kg, current_kg, status FROM carbon_targets "
        "ORDER BY target_year, code"
    )
    standings: list[dict[str, object]] = []
    for row in rows:
        base = row_int(row, "base_kg")
        target = row_int(row, "target_kg")
        current = row_int(row, "current_kg")
        standings.append(
            {
                "target_id": row_int(row, "id"),
                "code": str(row["code"]),
                "facility_id": row_int(row, "facility_id"),
                "label": str(row["label"]),
                "base_year": row_int(row, "base_year"),
                "base_kg": base,
                "target_year": row_int(row, "target_year"),
                "reduction_bp": row_int(row, "reduction_bp"),
                "target_kg": target,
                "current_kg": current,
                "headroom_kg": target - current,
                "progress_bp": target_progress_bp(base, target, current) if base > target else 0,
                "standing": target_standing(base, target, current) if base > target else "behind",
                "status": str(row["status"]),
            }
        )
    return standings


def verification_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Issued verification opinions and discrepancies, summed in SQL."""
    by_opinion = grouped_rows(
        store,
        "SELECT opinion, COUNT(*) AS statements, "
        "COALESCE(SUM(verified_kg), 0) AS verified_kg, "
        "COALESCE(SUM(discrepancy_kg), 0) AS discrepancy_kg "
        "FROM verification_statements WHERE status = 'issued' "
        "GROUP BY opinion ORDER BY opinion",
        ("opinion", "statements", "verified_kg", "discrepancy_kg"),
        ("opinion",),
    )
    totals = store.query_one(
        "SELECT COUNT(*) AS statements, "
        "COALESCE(SUM(discrepancy_kg), 0) AS discrepancy_kg "
        "FROM verification_statements WHERE status = 'issued'"
    )
    return {
        "by_opinion": by_opinion,
        "issued": row_int(totals, "statements") if totals else 0,
        "discrepancy_kg": row_int(totals, "discrepancy_kg") if totals else 0,
    }


def factor_catalogue(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Emission factors counted by scope and standing, in SQL."""
    return grouped_rows(
        store,
        "SELECT scope, status, COUNT(*) AS factors FROM emission_factors "
        "GROUP BY scope, status ORDER BY scope, status",
        ("scope", "status", "factors"),
        ("scope", "status"),
    )
