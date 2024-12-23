"""Scrap metals read models: lots, separation, bales, targets.

Totals aggregate in SQL grouped by metal type and status, so
a season of lots is summed by the database rather than loaded
into Python. Per-row standings reuse the exact rules in
:mod:`sortmark.metals` so a report figure always matches the
operation that produced it.
"""

from __future__ import annotations

from sortmark.metals import (
    bale_density_verdict,
    ferrous_share_bp,
    recovery_verdict,
    separation_recovery_bp,
    target_attainment_bp,
    target_shortfall_kg,
)
from sortmark.money import div_half_up, ratio_bp
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date


def _sum_int(row: dict[str, object], field: str) -> int:
    """SQL SUM column as an int; an empty sum reads as zero."""
    return row_int(row, field) if row[field] is not None else 0


def lots_by_metal_type(store: Store) -> list[dict[str, object]]:
    """Metal lots and gross weight by metal type and status."""
    rows = store.query(
        "SELECT metal_type, status, COUNT(*) AS lots, SUM(gross_kg) AS gross_kg, "
        "SUM(gross_kg * ferrous_bp) AS ferrous_weighted, "
        "SUM(gross_kg * contamination_bp) AS contamination_weighted, "
        "SUM(total_cents) AS total_cents "
        "FROM metal_lots GROUP BY metal_type, status ORDER BY metal_type, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        gross_kg = row_int(row, "gross_kg")
        result.append(
            {
                "metal_type": str(row["metal_type"]),
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "gross_kg": gross_kg,
                "mean_ferrous_bp": (
                    div_half_up(row_int(row, "ferrous_weighted"), gross_kg) if gross_kg else 0
                ),
                "mean_contamination_bp": (
                    div_half_up(row_int(row, "contamination_weighted"), gross_kg) if gross_kg else 0
                ),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def magnet_summary(store: Store) -> dict[str, object]:
    """Magnet run totals and ferrous recovery across recorded runs."""
    row = store.query_one(
        "SELECT COUNT(*) AS runs, SUM(input_kg) AS input_kg, "
        "SUM(ferrous_kg) AS ferrous_kg, SUM(nonferrous_kg) AS nonferrous_kg, "
        "SUM(reject_kg) AS reject_kg FROM magnet_separation_runs "
        "WHERE status = 'recorded'"
    )
    if row is None or row["input_kg"] is None:
        return {"runs": 0, "input_kg": 0, "ferrous_kg": 0, "recovery_bp": 0}
    input_kg = row_int(row, "input_kg")
    ferrous_kg = row_int(row, "ferrous_kg")
    nonferrous_kg = row_int(row, "nonferrous_kg")
    reject_kg = _sum_int(row, "reject_kg")
    recovery = separation_recovery_bp(ferrous_kg, input_kg)
    return {
        "runs": row_int(row, "runs"),
        "input_kg": input_kg,
        "ferrous_kg": ferrous_kg,
        "nonferrous_kg": nonferrous_kg,
        "reject_kg": reject_kg,
        "loss_kg": input_kg - ferrous_kg - nonferrous_kg - reject_kg,
        "recovery_bp": recovery,
        "recovery_verdict": recovery_verdict(recovery),
        "ferrous_share_bp": ferrous_share_bp(ferrous_kg, ferrous_kg + nonferrous_kg),
    }


def eddy_summary(store: Store) -> dict[str, object]:
    """Eddy-current totals and recovery across recorded runs."""
    row = store.query_one(
        "SELECT COUNT(*) AS runs, SUM(input_kg) AS input_kg, "
        "SUM(recovered_kg) AS recovered_kg, SUM(residue_kg) AS residue_kg, "
        "SUM(reject_kg) AS reject_kg FROM eddy_current_runs "
        "WHERE status = 'recorded'"
    )
    if row is None or row["input_kg"] is None:
        return {"runs": 0, "input_kg": 0, "recovered_kg": 0, "recovery_bp": 0}
    input_kg = row_int(row, "input_kg")
    recovered_kg = row_int(row, "recovered_kg")
    residue_kg = row_int(row, "residue_kg")
    reject_kg = _sum_int(row, "reject_kg")
    recovery = separation_recovery_bp(recovered_kg, input_kg)
    return {
        "runs": row_int(row, "runs"),
        "input_kg": input_kg,
        "recovered_kg": recovered_kg,
        "residue_kg": residue_kg,
        "reject_kg": reject_kg,
        "loss_kg": input_kg - recovered_kg - residue_kg - reject_kg,
        "recovery_bp": recovery,
        "recovery_verdict": recovery_verdict(recovery),
        "residue_bp": ratio_bp(residue_kg, input_kg),
    }


def shear_summary(store: Store) -> dict[str, object]:
    """Completed shear totals with yield and scrap shares."""
    row = store.query_one(
        "SELECT COUNT(*) AS orders, SUM(input_kg) AS input_kg, "
        "SUM(output_kg) AS output_kg, SUM(scrap_kg) AS scrap_kg "
        "FROM shear_orders WHERE status = 'completed'"
    )
    if row is None or row["input_kg"] is None:
        return {"orders": 0, "input_kg": 0, "output_kg": 0, "yield_bp": 0}
    input_kg = row_int(row, "input_kg")
    output_kg = row_int(row, "output_kg")
    scrap_kg = _sum_int(row, "scrap_kg")
    return {
        "orders": row_int(row, "orders"),
        "input_kg": input_kg,
        "output_kg": output_kg,
        "scrap_kg": scrap_kg,
        "loss_kg": input_kg - output_kg - scrap_kg,
        "yield_bp": ratio_bp(output_kg, input_kg),
        "scrap_bp": ratio_bp(scrap_kg, input_kg),
    }


def bales_by_metal_type(store: Store) -> list[dict[str, object]]:
    """Bale weight, value and mean density by metal type/status."""
    rows = store.query(
        "SELECT metal_type, status, COUNT(*) AS bales, SUM(kg) AS kg, "
        "SUM(total_cents) AS total_cents, "
        "SUM(kg * density_kg_per_m3) AS density_weighted "
        "FROM metal_bales GROUP BY metal_type, status ORDER BY metal_type, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        kg = row_int(row, "kg")
        density = div_half_up(row_int(row, "density_weighted"), kg) if kg else 0
        result.append(
            {
                "metal_type": str(row["metal_type"]),
                "status": str(row["status"]),
                "bales": row_int(row, "bales"),
                "kg": kg,
                "total_cents": row_int(row, "total_cents"),
                "mean_cents_per_kg": div_half_up(row_int(row, "total_cents"), kg) if kg else 0,
                "mean_density_kg_per_m3": density,
                "density_verdict": bale_density_verdict(density),
            }
        )
    return result


def target_standings(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Open metal targets by period end, with attainment."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id, code, label, facility_id, metal_type, period_end, "
        "target_kg, actual_kg, target_recovery_bp FROM metal_targets "
        "WHERE status = 'open' ORDER BY period_end, id"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        target_kg = row_int(row, "target_kg")
        actual_kg = row_int(row, "actual_kg")
        result.append(
            {
                "target_id": row_int(row, "id"),
                "code": str(row["code"]),
                "label": str(row["label"]),
                "facility_id": row_int(row, "facility_id"),
                "metal_type": str(row["metal_type"]),
                "period_end": str(row["period_end"]),
                "days_remaining": days_between(
                    "on_date", on_date, "period_end", str(row["period_end"])
                ),
                "target_kg": target_kg,
                "actual_kg": actual_kg,
                "attainment_bp": target_attainment_bp(actual_kg, target_kg),
                "shortfall_kg": target_shortfall_kg(actual_kg, target_kg),
                "target_recovery_bp": row_int(row, "target_recovery_bp"),
            }
        )
    return result


def metals_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined metals report for lots, separation and trading."""
    require_date("on_date", on_date)
    bales = bales_by_metal_type(store)
    targets = target_standings(store, on_date=on_date)
    lots = lots_by_metal_type(store)
    return {
        "on_date": on_date,
        "lots_by_metal_type": lots,
        "lot_kg": sum(row_int(row, "gross_kg") for row in lots),
        "magnet": magnet_summary(store),
        "eddy": eddy_summary(store),
        "shear": shear_summary(store),
        "bales_by_metal_type": bales,
        "bale_kg": sum(
            row_int(row, "kg") for row in bales if str(row["status"]) in ("stored", "reserved")
        ),
        "targets": targets,
        "open_targets": len(targets),
    }
