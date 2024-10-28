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
from sortmark.textiles import throughput_kg_per_hour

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


def sorting_totals(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Live sorting runs summed in SQL, with yield and throughput."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    row = store.query_one(
        "SELECT COUNT(*) AS runs, "
        "COALESCE(SUM(input_kg), 0) AS input_kg, "
        "COALESCE(SUM(reuse_kg), 0) AS reuse_kg, "
        "COALESCE(SUM(rag_kg), 0) AS rag_kg, "
        "COALESCE(SUM(fibre_kg), 0) AS fibre_kg, "
        "COALESCE(SUM(residue_kg), 0) AS residue_kg, "
        "COALESCE(SUM(minutes), 0) AS minutes "
        f"FROM sorting_line_runs WHERE {LIVE_RUN}{clause}",
        filter_params(facility_id),
    )
    totals = {
        field: row_int(row, field) if row else 0
        for field in (
            "runs",
            "input_kg",
            "reuse_kg",
            "rag_kg",
            "fibre_kg",
            "residue_kg",
            "minutes",
        )
    }
    recovered = totals["reuse_kg"] + totals["rag_kg"] + totals["fibre_kg"]
    return {
        "facility_id": facility_id,
        **totals,
        "recovered_kg": recovered,
        "yield_bp": ratio_bp(recovered, totals["input_kg"]),
        "reuse_share_bp": ratio_bp(totals["reuse_kg"], totals["input_kg"]),
        "residue_share_bp": ratio_bp(totals["residue_kg"], totals["input_kg"]),
        "throughput_kg_per_hour": (
            throughput_kg_per_hour(totals["input_kg"], totals["minutes"])
            if totals["minutes"]
            else 0
        ),
    }


def reuse_by_grade(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Garment batches grouped by reuse grade, most valuable first."""
    rows = store.query(
        "SELECT reuse_grade, COUNT(*) AS batches, "
        "COALESCE(SUM(item_count), 0) AS item_count, "
        "COALESCE(SUM(weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM garment_reuse_batches WHERE status != 'downgraded' "
        "GROUP BY reuse_grade ORDER BY total_cents DESC, reuse_grade"
    )
    return [
        {
            "reuse_grade": str(row["reuse_grade"]),
            "batches": row_int(row, "batches"),
            "item_count": row_int(row, "item_count"),
            "weight_kg": row_int(row, "weight_kg"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]


def rag_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Rag orders by status, with completed yield and value."""
    rows = store.query(
        "SELECT status, COUNT(*) AS orders, "
        "COALESCE(SUM(input_kg), 0) AS input_kg, "
        "COALESCE(SUM(output_kg), 0) AS output_kg, "
        "COALESCE(SUM(waste_kg), 0) AS waste_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM rag_cutting_orders GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "orders": row_int(row, "orders"),
            "input_kg": row_int(row, "input_kg"),
            "output_kg": row_int(row, "output_kg"),
            "waste_kg": row_int(row, "waste_kg"),
            "total_cents": row_int(row, "total_cents"),
            "yield_bp": ratio_bp(row_int(row, "output_kg"), row_int(row, "input_kg")),
        }
        for row in rows
    ]
    completed = next((row for row in by_status if row["status"] == "completed"), None)
    return {
        "by_status": by_status,
        "completed_orders": completed["orders"] if completed else 0,
        "completed_output_kg": completed["output_kg"] if completed else 0,
        "completed_yield_bp": completed["yield_bp"] if completed else 0,
        "completed_total_cents": completed["total_cents"] if completed else 0,
    }
