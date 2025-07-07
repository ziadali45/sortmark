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


def aggregates_by_type(store: Store) -> list[dict[str, object]]:
    """Aggregate grams and value by type, grading and status."""
    rows = store.query(
        "SELECT aggregate_type, grading, status, COUNT(*) AS lots, "
        "SUM(grams) AS grams, SUM(total_cents) AS total_cents, "
        "SUM(grams * fines_bp) AS fines_weighted, "
        "SUM(grams * contamination_bp) AS contamination_weighted "
        "FROM aggregate_lots GROUP BY aggregate_type, grading, status "
        "ORDER BY aggregate_type, grading, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        total = row_int(row, "total_cents")
        result.append(
            {
                "aggregate_type": str(row["aggregate_type"]),
                "grading": str(row["grading"]),
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "grams": grams,
                "total_cents": total,
                "mean_cents_per_kg": div_half_up(total * 1000, grams) if grams else 0,
                "mean_fines_bp": (
                    div_half_up(row_int(row, "fines_weighted"), grams) if grams else 0
                ),
                "mean_contamination_bp": (
                    div_half_up(row_int(row, "contamination_weighted"), grams) if grams else 0
                ),
            }
        )
    return result


def fines_by_status(store: Store) -> list[dict[str, object]]:
    """Fines grams, organic share and disposal cost by status."""
    rows = store.query(
        "SELECT status, COUNT(*) AS lots, SUM(grams) AS grams, "
        "SUM(grams * organic_bp) AS organic_weighted, "
        "SUM(total_cents) AS total_cents "
        "FROM fines_lots GROUP BY status ORDER BY status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        result.append(
            {
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "grams": grams,
                "mean_organic_bp": (
                    div_half_up(row_int(row, "organic_weighted"), grams) if grams else 0
                ),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def tests_by_method(store: Store) -> list[dict[str, object]]:
    """Issued calorific tests: heat, chlorine and fees by method."""
    rows = store.query(
        "SELECT method, COUNT(*) AS tests, "
        "SUM(calorific_kj_per_kg) AS calorific_total, "
        "SUM(chlorine_bp) AS chlorine_total, "
        "SUM(total_cents) AS total_cents FROM calorific_tests "
        "WHERE status = 'issued' GROUP BY method ORDER BY method"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        tests = row_int(row, "tests")
        mean_calorific = div_half_up(row_int(row, "calorific_total"), tests) if tests else 0
        result.append(
            {
                "method": str(row["method"]),
                "tests": tests,
                "mean_calorific_kj_per_kg": mean_calorific,
                "calorific_band": calorific_band(mean_calorific),
                "mean_chlorine_bp": (
                    div_half_up(row_int(row, "chlorine_total"), tests) if tests else 0
                ),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def shipments_by_status(store: Store) -> list[dict[str, object]]:
    """Shipment grams, bales, gross and net value by status."""
    rows = store.query(
        "SELECT status, COUNT(*) AS shipments, SUM(grams) AS grams, "
        "SUM(bales) AS bales, SUM(value_cents) AS value_cents, "
        "SUM(freight_cents) AS freight_cents, SUM(total_cents) AS total_cents "
        "FROM rdf_shipments GROUP BY status ORDER BY status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        value = row_int(row, "value_cents")
        bales = row_int(row, "bales")
        result.append(
            {
                "status": str(row["status"]),
                "shipments": row_int(row, "shipments"),
                "grams": grams,
                "bales": bales,
                "grams_per_bale": div_half_up(grams, bales) if bales else 0,
                "value_cents": value,
                "freight_cents": row_int(row, "freight_cents"),
                "total_cents": row_int(row, "total_cents"),
                "value_cents_per_kg": div_half_up(value * 1000, grams) if grams else 0,
            }
        )
    return result


def targets_by_status(store: Store) -> list[dict[str, object]]:
    """Production targets, attainment and bonuses by status."""
    rows = store.query(
        "SELECT status, COUNT(*) AS targets, "
        "SUM(target_grams) AS target_grams, "
        "SUM(achieved_grams) AS achieved_grams, "
        "SUM(total_cents) AS total_cents "
        "FROM rdf_targets GROUP BY status ORDER BY status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        target_grams = row_int(row, "target_grams")
        achieved = row_int(row, "achieved_grams")
        attainment = div_half_up(achieved * 10000, target_grams) if target_grams else 0
        result.append(
            {
                "status": str(row["status"]),
                "targets": row_int(row, "targets"),
                "target_grams": target_grams,
                "achieved_grams": achieved,
                "attainment_bp": attainment,
                "verdict": target_verdict(attainment),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def open_feedstock(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Received and quarantined feedstock awaiting a verdict."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id, code, label, facility_id, category, received_on, "
        "gross_grams, moisture_bp, chlorine_bp, status FROM rdf_feedstocks "
        "WHERE status IN ('received', 'quarantined') ORDER BY received_on, id"
    )
    return [
        {
            "feedstock_id": row_int(row, "id"),
            "code": str(row["code"]),
            "label": str(row["label"]),
            "facility_id": row_int(row, "facility_id"),
            "category": str(row["category"]),
            "received_on": str(row["received_on"]),
            "days_waiting": days_between(
                "received_on", str(row["received_on"]), "on_date", on_date
            ),
            "gross_grams": row_int(row, "gross_grams"),
            "moisture_bp": row_int(row, "moisture_bp"),
            "chlorine_bp": row_int(row, "chlorine_bp"),
            "status": str(row["status"]),
        }
        for row in rows
    ]


def rdf_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined RDF report for feedstock, bales, lots, targets."""
    require_date("on_date", on_date)
    feedstock = feedstock_by_category(store)
    bales = bales_by_grade(store)
    fines = fines_by_status(store)
    waiting = open_feedstock(store, on_date=on_date)
    return {
        "on_date": on_date,
        "feedstock_by_category": feedstock,
        "feedstock_grams": sum(row_int(row, "gross_grams") for row in feedstock),
        "batches": batch_summary(store),
        "bales_by_grade": bales,
        "stored_bale_grams": sum(
            row_int(row, "grams") for row in bales if str(row["status"]) == "stored"
        ),
        "aggregates_by_type": aggregates_by_type(store),
        "fines_by_status": fines,
        "manifested_fines_grams": sum(
            row_int(row, "grams") for row in fines if str(row["status"]) == "manifested"
        ),
        "tests_by_method": tests_by_method(store),
        "shipments_by_status": shipments_by_status(store),
        "targets_by_status": targets_by_status(store),
        "open_feedstock": waiting,
        "open_feedstock_count": len(waiting),
    }
