"""RDF read models: feedstock, batches, bales and lots.

Totals aggregate in SQL grouped by category, grade, type
and status, so a season of bales is summed by the database
rather than loaded into Python. Per-row standings reuse
the exact rules in :mod:`sortmark.rdf`.
"""

from __future__ import annotations

from sortmark.money import div_half_up, ratio_bp
from sortmark.rdf import calorific_band, rdf_yield_bp, target_verdict, yield_verdict
from sortmark.records import row_int
from sortmark.records import summary_int as _sum_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date


def feedstock_by_category(store: Store) -> list[dict[str, object]]:
    """Feedstock loads and grams by category and status."""
    rows = store.query(
        "SELECT category, status, COUNT(*) AS loads, "
        "SUM(gross_grams) AS gross_grams, "
        "SUM(expected_rdf_grams) AS expected_rdf_grams, "
        "SUM(gross_grams * moisture_bp) AS moisture_weighted, "
        "SUM(gross_grams * chlorine_bp) AS chlorine_weighted, "
        "SUM(total_cents) AS total_cents "
        "FROM rdf_feedstocks GROUP BY category, status ORDER BY category, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        gross = row_int(row, "gross_grams")
        result.append(
            {
                "category": str(row["category"]),
                "status": str(row["status"]),
                "loads": row_int(row, "loads"),
                "gross_grams": gross,
                "expected_rdf_grams": row_int(row, "expected_rdf_grams"),
                "mean_moisture_bp": (
                    div_half_up(row_int(row, "moisture_weighted"), gross) if gross else 0
                ),
                "mean_chlorine_bp": (
                    div_half_up(row_int(row, "chlorine_weighted"), gross) if gross else 0
                ),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def batch_summary(store: Store) -> dict[str, object]:
    """Completed batch totals with RDF yield and loss."""
    row = store.query_one(
        "SELECT COUNT(*) AS batches, SUM(input_grams) AS input_grams, "
        "SUM(rdf_grams) AS rdf_grams, "
        "SUM(aggregate_grams) AS aggregate_grams, "
        "SUM(fines_grams) AS fines_grams, "
        "SUM(reject_grams) AS reject_grams "
        "FROM rdf_batches WHERE status = 'completed'"
    )
    if row is None or row["input_grams"] is None:
        return {"batches": 0, "input_grams": 0, "rdf_grams": 0, "yield_bp": 0}
    input_grams = row_int(row, "input_grams")
    rdf_grams = row_int(row, "rdf_grams")
    aggregate = _sum_int(row, "aggregate_grams")
    fines = _sum_int(row, "fines_grams")
    reject = _sum_int(row, "reject_grams")
    yield_bp = rdf_yield_bp(rdf_grams, input_grams)
    return {
        "batches": row_int(row, "batches"),
        "input_grams": input_grams,
        "rdf_grams": rdf_grams,
        "aggregate_grams": aggregate,
        "fines_grams": fines,
        "reject_grams": reject,
        "loss_grams": input_grams - rdf_grams - aggregate - fines - reject,
        "yield_bp": yield_bp,
        "yield_verdict": yield_verdict(yield_bp, "mixed"),
        "aggregate_bp": ratio_bp(aggregate, input_grams),
        "fines_bp": ratio_bp(fines, input_grams),
        "reject_bp": ratio_bp(reject, input_grams),
    }


def bales_by_grade(store: Store) -> list[dict[str, object]]:
    """RDF bale grams, heat and value by grade and status."""
    rows = store.query(
        "SELECT grade, status, COUNT(*) AS bales, SUM(grams) AS grams, "
        "SUM(total_cents) AS total_cents, "
        "SUM(grams * calorific_kj_per_kg) AS calorific_weighted, "
        "SUM(grams * chlorine_bp) AS chlorine_weighted, "
        "SUM(volume_litres) AS volume_litres "
        "FROM rdf_bales GROUP BY grade, status ORDER BY grade, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        total = row_int(row, "total_cents")
        volume = row_int(row, "volume_litres")
        mean_calorific = (
            div_half_up(row_int(row, "calorific_weighted"), grams) if grams else 0
        )
        result.append(
            {
                "grade": str(row["grade"]),
                "status": str(row["status"]),
                "bales": row_int(row, "bales"),
                "grams": grams,
                "total_cents": total,
                "mean_cents_per_kg": div_half_up(total * 1000, grams) if grams else 0,
                "mean_calorific_kj_per_kg": mean_calorific,
                "calorific_band": calorific_band(mean_calorific),
                "mean_chlorine_bp": (
                    div_half_up(row_int(row, "chlorine_weighted"), grams) if grams else 0
                ),
                "density_kg_per_m3": div_half_up(grams, volume) if volume else 0,
            }
        )
    return result
