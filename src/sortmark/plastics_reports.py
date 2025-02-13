"""Plastics read models: bales, samples, wash, flake, pellets.

Aggregation happens in SQL: bales, samples, runs, batches,
lots and shipments are grouped and summed by the database,
never loaded whole into Python to count. Per-row figures
(yields, loss shares, recovery) are then derived from those
exact aggregates through the shared rules in
:mod:`sortmark.plastics`. Void runs never count toward a
total, and rejected bales stay visible beside the net
kilograms they failed to contribute.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params

LIVE_RUN = "status IN ('recorded', 'verified')"


def bale_status_totals(store: Store) -> list[dict[str, object]]:
    """Bales counted and weighed by status, through the shared helper."""
    return status_totals(
        store,
        "plastic_bales",
        "bales",
        (("gross_kg", "gross_kg"), ("net_kg", "net_kg"), ("total_cents", "total_cents")),
    )


def pellet_status_totals(store: Store) -> list[dict[str, object]]:
    """Pellet lots counted, weighed and valued by status."""
    return status_totals(
        store,
        "pellet_lots",
        "lots",
        (("weight_kg", "weight_kg"), ("total_cents", "total_cents")),
    )


def bales_by_resin(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Received bales grouped by resin type, heaviest net first."""
    clause = " WHERE b.facility_id = ?" if facility_id is not None else ""
    rows = store.query(
        "SELECT r.id AS resin_id, r.code AS resin_code_label, r.resin_code AS resin_code, "
        "COUNT(b.id) AS bales, "
        "COALESCE(SUM(b.gross_kg), 0) AS gross_kg, "
        "COALESCE(SUM(b.net_kg), 0) AS net_kg, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(CASE WHEN b.status = 'rejected' THEN 1 ELSE 0 END), 0) "
        "AS rejected_bales, "
        "COALESCE(SUM(CASE WHEN b.status = 'rejected' THEN b.gross_kg ELSE 0 END), 0) "
        "AS rejected_kg "
        "FROM resin_types r LEFT JOIN plastic_bales b ON b.resin_id = r.id"
        f"{clause} GROUP BY r.id ORDER BY net_kg DESC, r.code",
        filter_params(facility_id),
    )
    return [
        {
            "resin_id": row_int(row, "resin_id"),
            "code": str(row["resin_code_label"]),
            "resin_code": str(row["resin_code"]),
            "bales": row_int(row, "bales"),
            "gross_kg": row_int(row, "gross_kg"),
            "net_kg": row_int(row, "net_kg"),
            "total_cents": row_int(row, "total_cents"),
            "rejected_bales": row_int(row, "rejected_bales"),
            "rejected_kg": row_int(row, "rejected_kg"),
            "net_share_bp": ratio_bp(row_int(row, "net_kg"), row_int(row, "gross_kg")),
        }
        for row in rows
    ]


def bales_by_grade(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Bales grouped by contamination grade, most valuable first."""
    rows = store.query(
        "SELECT bale_grade, COUNT(*) AS bales, "
        "COALESCE(SUM(gross_kg), 0) AS gross_kg, "
        "COALESCE(SUM(net_kg), 0) AS net_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM plastic_bales GROUP BY bale_grade ORDER BY total_cents DESC, bale_grade"
    )
    return [
        {
            "bale_grade": str(row["bale_grade"]),
            "bales": row_int(row, "bales"),
            "gross_kg": row_int(row, "gross_kg"),
            "net_kg": row_int(row, "net_kg"),
            "total_cents": row_int(row, "total_cents"),
            "net_share_bp": ratio_bp(row_int(row, "net_kg"), row_int(row, "gross_kg")),
        }
        for row in rows
    ]


def samples_by_verdict(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live contamination samples grouped by verdict."""
    rows = store.query(
        "SELECT verdict, COUNT(*) AS samples, "
        "COALESCE(SUM(sample_grams), 0) AS sample_grams, "
        "COALESCE(SUM(contaminant_grams), 0) AS contaminant_grams "
        f"FROM contamination_samples WHERE {LIVE_RUN} "
        "GROUP BY verdict ORDER BY verdict"
    )
    return [
        {
            "verdict": str(row["verdict"]),
            "samples": row_int(row, "samples"),
            "sample_grams": row_int(row, "sample_grams"),
            "contaminant_grams": row_int(row, "contaminant_grams"),
            "contamination_bp": ratio_bp(
                row_int(row, "contaminant_grams"), row_int(row, "sample_grams")
            ),
        }
        for row in rows
    ]
