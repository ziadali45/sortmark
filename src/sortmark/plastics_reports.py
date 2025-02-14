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
from sortmark.plastics import throughput_kg_per_hour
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


def wash_totals(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Live wash runs summed in SQL, with loss and throughput."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    row = store.query_one(
        "SELECT COUNT(*) AS runs, "
        "COALESCE(SUM(input_kg), 0) AS input_kg, "
        "COALESCE(SUM(washed_kg), 0) AS washed_kg, "
        "COALESCE(SUM(loss_kg), 0) AS loss_kg, "
        "COALESCE(SUM(minutes), 0) AS minutes "
        f"FROM wash_line_runs WHERE {LIVE_RUN}{clause}",
        filter_params(facility_id),
    )
    totals = {
        field: row_int(row, field) if row else 0
        for field in ("runs", "input_kg", "washed_kg", "loss_kg", "minutes")
    }
    return {
        "facility_id": facility_id,
        **totals,
        "loss_bp": ratio_bp(totals["loss_kg"], totals["input_kg"]),
        "yield_bp": ratio_bp(totals["washed_kg"], totals["input_kg"]),
        "throughput_kg_per_hour": (
            throughput_kg_per_hour(totals["input_kg"], totals["minutes"])
            if totals["minutes"]
            else 0
        ),
    }


def flake_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Flake batches by status, with live yield and value."""
    rows = store.query(
        "SELECT status, COUNT(*) AS batches, "
        "COALESCE(SUM(input_kg), 0) AS input_kg, "
        "COALESCE(SUM(flake_kg), 0) AS flake_kg, "
        "COALESCE(SUM(fines_kg), 0) AS fines_kg, "
        "COALESCE(SUM(waste_kg), 0) AS waste_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM flake_batches GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "batches": row_int(row, "batches"),
            "input_kg": row_int(row, "input_kg"),
            "flake_kg": row_int(row, "flake_kg"),
            "fines_kg": row_int(row, "fines_kg"),
            "waste_kg": row_int(row, "waste_kg"),
            "total_cents": row_int(row, "total_cents"),
            "yield_bp": ratio_bp(row_int(row, "flake_kg"), row_int(row, "input_kg")),
        }
        for row in rows
    ]
    live = [row for row in by_status if row["status"] != "rejected"]
    live_input = sum(int(str(row["input_kg"])) for row in live)
    live_flake = sum(int(str(row["flake_kg"])) for row in live)
    return {
        "by_status": by_status,
        "live_batches": sum(int(str(row["batches"])) for row in live),
        "live_flake_kg": live_flake,
        "live_yield_bp": ratio_bp(live_flake, live_input),
        "live_total_cents": sum(int(str(row["total_cents"])) for row in live),
    }


def extrusion_totals(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Live extrusion runs summed in SQL, with yield and throughput."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    row = store.query_one(
        "SELECT COUNT(*) AS runs, "
        "COALESCE(SUM(input_kg), 0) AS input_kg, "
        "COALESCE(SUM(pellet_kg), 0) AS pellet_kg, "
        "COALESCE(SUM(scrap_kg), 0) AS scrap_kg, "
        "COALESCE(SUM(minutes), 0) AS minutes "
        f"FROM extrusion_runs WHERE {LIVE_RUN}{clause}",
        filter_params(facility_id),
    )
    totals = {
        field: row_int(row, field) if row else 0
        for field in ("runs", "input_kg", "pellet_kg", "scrap_kg", "minutes")
    }
    return {
        "facility_id": facility_id,
        **totals,
        "yield_bp": ratio_bp(totals["pellet_kg"], totals["input_kg"]),
        "scrap_bp": ratio_bp(totals["scrap_kg"], totals["input_kg"]),
        "throughput_kg_per_hour": (
            throughput_kg_per_hour(totals["input_kg"], totals["minutes"])
            if totals["minutes"]
            else 0
        ),
    }


def pellets_by_resin(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live pellet lots grouped by resin type, most valuable first."""
    rows = store.query(
        "SELECT r.code AS code, r.resin_code AS resin_code, COUNT(p.id) AS lots, "
        "COALESCE(SUM(p.weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(p.total_cents), 0) AS total_cents "
        "FROM resin_types r JOIN pellet_lots p ON p.resin_id = r.id "
        "WHERE p.status IN ('produced', 'stored', 'shipped') "
        "GROUP BY r.id ORDER BY total_cents DESC, r.code"
    )
    return [
        {
            "code": str(row["code"]),
            "resin_code": str(row["resin_code"]),
            "lots": row_int(row, "lots"),
            "weight_kg": row_int(row, "weight_kg"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]


def shipment_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Plastic shipments by status, with dispatched weight and value."""
    rows = store.query(
        "SELECT status, COUNT(*) AS shipments, "
        "COALESCE(SUM(weight_kg), 0) AS weight_kg, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM plastic_shipments GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "shipments": row_int(row, "shipments"),
            "weight_kg": row_int(row, "weight_kg"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]
    dispatched = next((row for row in by_status if row["status"] == "dispatched"), None)
    delivered = next((row for row in by_status if row["status"] == "delivered"), None)
    shipped_kg = (int(str(dispatched["weight_kg"])) if dispatched else 0) + (
        int(str(delivered["weight_kg"])) if delivered else 0
    )
    shipped_cents = (int(str(dispatched["total_cents"])) if dispatched else 0) + (
        int(str(delivered["total_cents"])) if delivered else 0
    )
    return {
        "by_status": by_status,
        "shipped_kg": shipped_kg,
        "shipped_total_cents": shipped_cents,
    }


def resin_catalogue(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Resin types counted by resin code and standing, in SQL."""
    rows = store.query(
        "SELECT resin_code, status, COUNT(*) AS resins, "
        "COALESCE(SUM(bale_price_cents_per_kg), 0) AS bale_price_cents_per_kg, "
        "COALESCE(SUM(pellet_price_cents_per_kg), 0) AS pellet_price_cents_per_kg "
        "FROM resin_types GROUP BY resin_code, status ORDER BY resin_code, status"
    )
    return [
        {
            "resin_code": str(row["resin_code"]),
            "status": str(row["status"]),
            "resins": row_int(row, "resins"),
            "bale_price_cents_per_kg": row_int(row, "bale_price_cents_per_kg"),
            "pellet_price_cents_per_kg": row_int(row, "pellet_price_cents_per_kg"),
        }
        for row in rows
    ]


def plastics_report(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Combined plastics report: bales, wash, flake, pellets, shipments."""
    wash = wash_totals(store, registry, facility_id=facility_id)
    extrusion = extrusion_totals(store, registry, facility_id=facility_id)
    shipments = shipment_summary(store, registry)
    return {
        "facility_id": facility_id,
        "bale_status": bale_status_totals(store),
        "bales_by_resin": bales_by_resin(store, registry, facility_id=facility_id),
        "bales_by_grade": bales_by_grade(store, registry),
        "samples_by_verdict": samples_by_verdict(store, registry),
        "wash": wash,
        "washed_kg": wash["washed_kg"],
        "flake": flake_summary(store, registry),
        "extrusion": extrusion,
        "pellet_kg": extrusion["pellet_kg"],
        "pellet_status": pellet_status_totals(store),
        "pellets_by_resin": pellets_by_resin(store, registry),
        "shipments": shipments,
        "shipped_kg": shipments["shipped_kg"],
        "resins": resin_catalogue(store, registry),
    }
