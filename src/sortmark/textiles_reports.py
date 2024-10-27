"""Textile read models: lots, sorting, reuse, rags, bales, targets.

Aggregation happens in SQL: lots, runs, batches, orders and
bales are grouped and summed by the database, never loaded
whole into Python to count. Per-row figures (yields,
attainment, standing) are then derived from those exact
aggregates through the shared rules in
:mod:`sortmark.textiles`. Void sorting runs never count
toward a total, and rejected lots stay visible beside the
net kilograms they failed to contribute.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params

LIVE_RUN = "status IN ('recorded', 'verified')"


def lot_status_totals(store: Store) -> list[dict[str, object]]:
    """Lots counted and weighed by status, through the shared helper."""
    return status_totals(
        store,
        "textile_lots",
        "lots",
        (("gross_kg", "gross_kg"), ("net_kg", "net_kg")),
    )


def bale_status_totals(store: Store) -> list[dict[str, object]]:
    """Bales counted, weighed and valued by status."""
    return status_totals(
        store,
        "fibre_bales",
        "bales",
        (("weight_kg", "weight_kg"), ("total_cents", "total_cents")),
    )


def lots_by_source(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Received lots grouped by source, heaviest net first."""
    clause = " WHERE l.facility_id = ?" if facility_id is not None else ""
    rows = store.query(
        "SELECT s.id AS source_id, s.code AS source_code, s.kind AS kind, "
        "COUNT(l.id) AS lots, "
        "COALESCE(SUM(l.gross_kg), 0) AS gross_kg, "
        "COALESCE(SUM(l.net_kg), 0) AS net_kg, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN 1 ELSE 0 END), 0) "
        "AS rejected_lots, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN l.gross_kg ELSE 0 END), 0) "
        "AS rejected_kg "
        "FROM textile_sources s LEFT JOIN textile_lots l ON l.source_id = s.id"
        f"{clause} GROUP BY s.id ORDER BY net_kg DESC, s.code",
        filter_params(facility_id),
    )
    return [
        {
            "source_id": row_int(row, "source_id"),
            "source_code": str(row["source_code"]),
            "kind": str(row["kind"]),
            "lots": row_int(row, "lots"),
            "gross_kg": row_int(row, "gross_kg"),
            "net_kg": row_int(row, "net_kg"),
            "rejected_lots": row_int(row, "rejected_lots"),
            "rejected_kg": row_int(row, "rejected_kg"),
            "net_share_bp": ratio_bp(row_int(row, "net_kg"), row_int(row, "gross_kg")),
        }
        for row in rows
    ]


def lots_by_kind(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Lots grouped by source kind, heaviest net first."""
    rows = store.query(
        "SELECT s.kind AS kind, COUNT(l.id) AS lots, "
        "COALESCE(SUM(l.gross_kg), 0) AS gross_kg, "
        "COALESCE(SUM(l.net_kg), 0) AS net_kg "
        "FROM textile_sources s JOIN textile_lots l ON l.source_id = s.id "
        "GROUP BY s.kind ORDER BY net_kg DESC, s.kind"
    )
    return [
        {
            "kind": str(row["kind"]),
            "lots": row_int(row, "lots"),
            "gross_kg": row_int(row, "gross_kg"),
            "net_kg": row_int(row, "net_kg"),
        }
        for row in rows
    ]
