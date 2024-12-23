"""Scrap metals read models: lots, separation, bales, targets.

Totals aggregate in SQL grouped by metal type and status, so
a season of lots is summed by the database rather than loaded
into Python. Per-row standings reuse the exact rules in
:mod:`sortmark.metals` so a report figure always matches the
operation that produced it.
"""

from __future__ import annotations

from sortmark.metals import ferrous_share_bp, recovery_verdict, separation_recovery_bp
from sortmark.money import div_half_up, ratio_bp
from sortmark.records import row_int
from sortmark.store import Store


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
