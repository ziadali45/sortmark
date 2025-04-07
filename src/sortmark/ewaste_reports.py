"""E-waste read models: intakes, batches, lots and shipments.

Totals aggregate in SQL grouped by category, grade, chemistry
and status, so a season of devices is summed by the database
rather than loaded into Python. Per-row standings reuse the
exact rules in :mod:`sortmark.ewaste`.
"""

from __future__ import annotations

from sortmark.ewaste import recovery_yield_bp, yield_verdict
from sortmark.money import div_half_up, ratio_bp
from sortmark.records import row_int
from sortmark.records import summary_int as _sum_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date


def intakes_by_category(store: Store) -> list[dict[str, object]]:
    """Device intakes, units and grams by category and status."""
    rows = store.query(
        "SELECT category, status, COUNT(*) AS intakes, SUM(units) AS units, "
        "SUM(gross_grams) AS gross_grams, "
        "SUM(data_bearing_units) AS data_bearing_units, "
        "SUM(expected_recovered_grams) AS expected_recovered_grams, "
        "SUM(total_cents) AS total_cents "
        "FROM device_intakes GROUP BY category, status ORDER BY category, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        gross = row_int(row, "gross_grams")
        units = row_int(row, "units")
        result.append(
            {
                "category": str(row["category"]),
                "status": str(row["status"]),
                "intakes": row_int(row, "intakes"),
                "units": units,
                "gross_grams": gross,
                "data_bearing_units": row_int(row, "data_bearing_units"),
                "expected_recovered_grams": row_int(row, "expected_recovered_grams"),
                "grams_per_unit": div_half_up(gross, units) if units else 0,
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def dismantle_summary(store: Store) -> dict[str, object]:
    """Completed batch totals with recovered yield and loss."""
    row = store.query_one(
        "SELECT COUNT(*) AS batches, SUM(input_grams) AS input_grams, "
        "SUM(recovered_grams) AS recovered_grams, "
        "SUM(residue_grams) AS residue_grams, "
        "SUM(hazardous_grams) AS hazardous_grams, "
        "SUM(units_processed) AS units_processed "
        "FROM dismantle_batches WHERE status = 'completed'"
    )
    if row is None or row["input_grams"] is None:
        return {"batches": 0, "input_grams": 0, "recovered_grams": 0, "yield_bp": 0}
    input_grams = row_int(row, "input_grams")
    recovered = row_int(row, "recovered_grams")
    residue = _sum_int(row, "residue_grams")
    hazardous = _sum_int(row, "hazardous_grams")
    yield_bp = recovery_yield_bp(recovered, input_grams)
    return {
        "batches": row_int(row, "batches"),
        "input_grams": input_grams,
        "recovered_grams": recovered,
        "residue_grams": residue,
        "hazardous_grams": hazardous,
        "units_processed": _sum_int(row, "units_processed"),
        "loss_grams": input_grams - recovered - residue - hazardous,
        "yield_bp": yield_bp,
        "yield_verdict": yield_verdict(yield_bp, "mixed"),
        "residue_bp": ratio_bp(residue, input_grams),
        "hazardous_bp": ratio_bp(hazardous, input_grams),
    }


def board_lots_by_grade(store: Store) -> list[dict[str, object]]:
    """Circuit-board grams and value by grade and status."""
    rows = store.query(
        "SELECT grade, status, COUNT(*) AS lots, SUM(grams) AS grams, "
        "SUM(total_cents) AS total_cents, "
        "SUM(grams * contamination_bp) AS contamination_weighted "
        "FROM circuit_board_lots GROUP BY grade, status ORDER BY grade, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        total = row_int(row, "total_cents")
        result.append(
            {
                "grade": str(row["grade"]),
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "grams": grams,
                "total_cents": total,
                "mean_cents_per_kg": div_half_up(total * 1000, grams) if grams else 0,
                "mean_contamination_bp": (
                    div_half_up(row_int(row, "contamination_weighted"), grams) if grams else 0
                ),
            }
        )
    return result
