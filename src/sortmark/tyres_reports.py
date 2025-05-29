"""Tyre read models: lots, shredding, products, shipments, targets.

Aggregation happens in SQL: lots, batches, product lots,
shipments and targets are grouped and summed by the database,
never loaded whole into Python to count. Per-row figures
(yields, recovery, attainment) are then derived from those
exact aggregates through the shared rules in
:mod:`sortmark.tyres`. Void batches never count toward a
total, and rejected lots stay visible beside the usable
grams they failed to contribute.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params
from sortmark.tyres import target_attainment_bp, throughput_grams_per_hour

LIVE_BATCH = "status IN ('recorded', 'verified')"


def lot_status_totals(store: Store) -> list[dict[str, object]]:
    """Tyre lots counted and weighed by status, shared helper."""
    return status_totals(
        store,
        "tyre_lots",
        "lots",
        (
            ("gross_grams", "gross_grams"),
            ("usable_grams", "usable_grams"),
            ("total_cents", "total_cents"),
        ),
    )


def crumb_status_totals(store: Store) -> list[dict[str, object]]:
    """Crumb lots counted, weighed and valued by status."""
    return status_totals(
        store,
        "crumb_lots",
        "lots",
        (("weight_grams", "weight_grams"), ("total_cents", "total_cents")),
    )


def lots_by_source(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Received lots grouped by tyre source, heaviest usable first."""
    clause = " WHERE l.facility_id = ?" if facility_id is not None else ""
    rows = store.query(
        "SELECT s.id AS source_id, s.code AS code, s.source_kind AS source_kind, "
        "COUNT(l.id) AS lots, "
        "COALESCE(SUM(l.tyre_count), 0) AS tyre_count, "
        "COALESCE(SUM(l.gross_grams), 0) AS gross_grams, "
        "COALESCE(SUM(l.usable_grams), 0) AS usable_grams, "
        "COALESCE(SUM(l.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN 1 ELSE 0 END), 0) "
        "AS rejected_lots, "
        "COALESCE(SUM(CASE WHEN l.status = 'rejected' THEN l.gross_grams ELSE 0 END), 0) "
        "AS rejected_grams "
        "FROM tyre_sources s LEFT JOIN tyre_lots l ON l.source_id = s.id"
        f"{clause} GROUP BY s.id ORDER BY usable_grams DESC, s.code",
        filter_params(facility_id),
    )
    return [
        {
            "source_id": row_int(row, "source_id"),
            "code": str(row["code"]),
            "source_kind": str(row["source_kind"]),
            "lots": row_int(row, "lots"),
            "tyre_count": row_int(row, "tyre_count"),
            "gross_grams": row_int(row, "gross_grams"),
            "usable_grams": row_int(row, "usable_grams"),
            "total_cents": row_int(row, "total_cents"),
            "rejected_lots": row_int(row, "rejected_lots"),
            "rejected_grams": row_int(row, "rejected_grams"),
            "usable_share_bp": ratio_bp(row_int(row, "usable_grams"), row_int(row, "gross_grams")),
        }
        for row in rows
    ]


def lots_by_grade(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Tyre lots grouped by wear grade, most valuable first."""
    rows = store.query(
        "SELECT wear_grade, COUNT(*) AS lots, "
        "COALESCE(SUM(tyre_count), 0) AS tyre_count, "
        "COALESCE(SUM(gross_grams), 0) AS gross_grams, "
        "COALESCE(SUM(usable_grams), 0) AS usable_grams, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM tyre_lots GROUP BY wear_grade ORDER BY total_cents DESC, wear_grade"
    )
    return [
        {
            "wear_grade": str(row["wear_grade"]),
            "lots": row_int(row, "lots"),
            "tyre_count": row_int(row, "tyre_count"),
            "gross_grams": row_int(row, "gross_grams"),
            "usable_grams": row_int(row, "usable_grams"),
            "total_cents": row_int(row, "total_cents"),
            "usable_share_bp": ratio_bp(row_int(row, "usable_grams"), row_int(row, "gross_grams")),
        }
        for row in rows
    ]


def shred_totals(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Live shred batches summed in SQL, with split and throughput."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    row = store.query_one(
        "SELECT COUNT(*) AS batches, "
        "COALESCE(SUM(input_grams), 0) AS input_grams, "
        "COALESCE(SUM(crumb_grams), 0) AS crumb_grams, "
        "COALESCE(SUM(steel_grams), 0) AS steel_grams, "
        "COALESCE(SUM(fluff_grams), 0) AS fluff_grams, "
        "COALESCE(SUM(waste_grams), 0) AS waste_grams, "
        "COALESCE(SUM(minutes), 0) AS minutes "
        f"FROM shred_batches WHERE {LIVE_BATCH}{clause}",
        filter_params(facility_id),
    )
    fields: tuple[str, ...] = ("batches", "input_grams", "crumb_grams", "steel_grams")
    fields += ("fluff_grams", "waste_grams", "minutes")
    totals = {field: row_int(row, field) if row else 0 for field in fields}
    recovered = totals["crumb_grams"] + totals["steel_grams"] + totals["fluff_grams"]
    return {
        "facility_id": facility_id,
        **totals,
        "recovered_grams": recovered,
        "crumb_share_bp": ratio_bp(totals["crumb_grams"], totals["input_grams"]),
        "steel_share_bp": ratio_bp(totals["steel_grams"], totals["input_grams"]),
        "fluff_share_bp": ratio_bp(totals["fluff_grams"], totals["input_grams"]),
        "recovery_bp": ratio_bp(recovered, totals["input_grams"]),
        "waste_bp": ratio_bp(totals["waste_grams"], totals["input_grams"]),
        "throughput_grams_per_hour": (
            throughput_grams_per_hour(totals["input_grams"], totals["minutes"])
            if totals["minutes"]
            else 0
        ),
    }


def _product_summary(store: Store, table: str) -> dict[str, object]:
    """One recovered product table by status, with live totals.

    The table name comes only from the callers below, never
    from caller input; rejected lots stay visible by status
    but never count toward the live grams or value.
    """
    rows = store.query(
        "SELECT status, COUNT(*) AS lots, "
        "COALESCE(SUM(weight_grams), 0) AS weight_grams, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        f"FROM {table} GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "lots": row_int(row, "lots"),
            "weight_grams": row_int(row, "weight_grams"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]
    live = [row for row in by_status if row["status"] != "rejected"]
    return {
        "by_status": by_status,
        "live_lots": sum(int(str(row["lots"])) for row in live),
        "live_weight_grams": sum(int(str(row["weight_grams"])) for row in live),
        "live_total_cents": sum(int(str(row["total_cents"])) for row in live),
    }


def crumb_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Crumb lots by status, with live grams and value."""
    return _product_summary(store, "crumb_lots")


def steel_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Steel wire lots by status, with live grams and value."""
    return _product_summary(store, "steel_wire_lots")


def fluff_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Textile fluff lots by status, with live grams and value."""
    return _product_summary(store, "textile_fluff_lots")


def crumb_by_mesh(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live crumb lots grouped by mesh size, most valuable first."""
    rows = store.query(
        "SELECT mesh_size, COUNT(*) AS lots, "
        "COALESCE(SUM(weight_grams), 0) AS weight_grams, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM crumb_lots WHERE status IN ('produced', 'stored', 'shipped') "
        "GROUP BY mesh_size ORDER BY total_cents DESC, mesh_size"
    )
    return [
        {
            "mesh_size": row_int(row, "mesh_size"),
            "lots": row_int(row, "lots"),
            "weight_grams": row_int(row, "weight_grams"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]


def shipment_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Rubber shipments by status, with shipped grams and value."""
    rows = store.query(
        "SELECT status, COUNT(*) AS shipments, "
        "COALESCE(SUM(weight_grams), 0) AS weight_grams, "
        "COALESCE(SUM(total_cents), 0) AS total_cents "
        "FROM rubber_shipments GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "shipments": row_int(row, "shipments"),
            "weight_grams": row_int(row, "weight_grams"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]
    shipped = [row for row in by_status if row["status"] in ("dispatched", "delivered")]
    return {
        "by_status": by_status,
        "shipped_grams": sum(int(str(row["weight_grams"])) for row in shipped),
        "shipped_total_cents": sum(int(str(row["total_cents"])) for row in shipped),
    }


def target_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Tyre targets by status, with summed attainment inputs."""
    rows = store.query(
        "SELECT status, COUNT(*) AS targets, "
        "COALESCE(SUM(target_grams), 0) AS target_grams, "
        "COALESCE(SUM(achieved_grams), 0) AS achieved_grams "
        "FROM tyre_targets GROUP BY status ORDER BY status"
    )
    by_status = [
        {
            "status": str(row["status"]),
            "targets": row_int(row, "targets"),
            "target_grams": row_int(row, "target_grams"),
            "achieved_grams": row_int(row, "achieved_grams"),
            "attainment_bp": (
                target_attainment_bp(row_int(row, "achieved_grams"), row_int(row, "target_grams"))
                if row_int(row, "target_grams")
                else 0
            ),
        }
        for row in rows
    ]
    closed = [row for row in by_status if row["status"] in ("met", "missed", "closed")]
    closed_target = sum(int(str(row["target_grams"])) for row in closed)
    closed_achieved = sum(int(str(row["achieved_grams"])) for row in closed)
    return {
        "by_status": by_status,
        "closed_targets": sum(int(str(row["targets"])) for row in closed),
        "closed_target_grams": closed_target,
        "closed_achieved_grams": closed_achieved,
        "closed_attainment_bp": (
            target_attainment_bp(closed_achieved, closed_target) if closed_target else 0
        ),
    }


def source_catalogue(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Tyre sources counted by kind and standing, in SQL."""
    rows = store.query(
        "SELECT source_kind, status, COUNT(*) AS sources, "
        "COALESCE(SUM(lot_price_cents_per_kg), 0) AS lot_price_cents_per_kg, "
        "COALESCE(SUM(crumb_price_cents_per_kg), 0) AS crumb_price_cents_per_kg "
        "FROM tyre_sources GROUP BY source_kind, status ORDER BY source_kind, status"
    )
    return [
        {
            "source_kind": str(row["source_kind"]),
            "status": str(row["status"]),
            "sources": row_int(row, "sources"),
            "lot_price_cents_per_kg": row_int(row, "lot_price_cents_per_kg"),
            "crumb_price_cents_per_kg": row_int(row, "crumb_price_cents_per_kg"),
        }
        for row in rows
    ]


def tyres_report(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Combined tyres report: lots, shredding, products, targets."""
    shred = shred_totals(store, registry, facility_id=facility_id)
    shipments = shipment_summary(store, registry)
    crumb = crumb_summary(store, registry)
    return {
        "facility_id": facility_id,
        "lot_status": lot_status_totals(store),
        "lots_by_source": lots_by_source(store, registry, facility_id=facility_id),
        "lots_by_grade": lots_by_grade(store, registry),
        "shred": shred,
        "recovered_grams": shred["recovered_grams"],
        "crumb": crumb,
        "crumb_grams": crumb["live_weight_grams"],
        "crumb_status": crumb_status_totals(store),
        "crumb_by_mesh": crumb_by_mesh(store, registry),
        "steel": steel_summary(store, registry),
        "fluff": fluff_summary(store, registry),
        "shipments": shipments,
        "shipped_grams": shipments["shipped_grams"],
        "targets": target_summary(store, registry),
        "sources": source_catalogue(store, registry),
    }
