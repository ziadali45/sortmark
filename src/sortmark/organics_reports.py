"""Organics read models: feedstock, windrows, compost, biogas.

Totals aggregate in SQL grouped by kind, status and grade, so
a season of batches is summed by the database rather than
loaded into Python. Per-row standings reuse the exact rules
in :mod:`sortmark.organics` so a report figure always matches
the operation that produced it.
"""

from __future__ import annotations

from sortmark.money import div_half_up, ratio_bp
from sortmark.organics import (
    digestate_fill_bp,
    digestate_standing,
    expected_phase,
    mass_loss_bp,
    windrow_age_days,
)
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


def feedstock_by_kind(store: Store) -> list[dict[str, object]]:
    """Feedstock batches and wet weight by kind and status."""
    rows = store.query(
        "SELECT kind, status, COUNT(*) AS batches, SUM(wet_kg) AS wet_kg, "
        "SUM(wet_kg * moisture_bp) AS moisture_weighted "
        "FROM feedstock_batches GROUP BY kind, status ORDER BY kind, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        wet_kg = row_int(row, "wet_kg")
        result.append(
            {
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "batches": row_int(row, "batches"),
                "wet_kg": wet_kg,
                "mean_moisture_bp": (
                    div_half_up(row_int(row, "moisture_weighted"), wet_kg) if wet_kg else 0
                ),
            }
        )
    return result


def windrow_standings(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Live windrows by age, oldest first, with mass loss."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id, code, label, facility_id, formed_on, initial_kg, current_kg, status "
        "FROM windrows WHERE status != 'closed' ORDER BY formed_on, id"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        age = windrow_age_days(str(row["formed_on"]), on_date)
        initial = row_int(row, "initial_kg")
        current = row_int(row, "current_kg")
        result.append(
            {
                "windrow_id": row_int(row, "id"),
                "code": str(row["code"]),
                "label": str(row["label"]),
                "facility_id": row_int(row, "facility_id"),
                "status": str(row["status"]),
                "age_days": age,
                "expected_phase": expected_phase(age),
                "initial_kg": initial,
                "current_kg": current,
                "mass_loss_bp": mass_loss_bp(initial, current) if initial else 0,
            }
        )
    return result


def _sum_int(row: dict[str, object], field: str) -> int:
    """SQL SUM column as an int; an empty sum reads as zero."""
    return row_int(row, field) if row[field] is not None else 0


def turning_compliance(store: Store) -> dict[str, object]:
    """Turning counts and sanitising share across recorded turns."""
    row = store.query_one(
        "SELECT COUNT(*) AS turnings, "
        "SUM(CASE WHEN temp_before_c_x10 BETWEEN 550 AND 700 THEN 1 ELSE 0 END) "
        "AS sanitising, "
        "SUM(CASE WHEN temp_before_c_x10 > 750 THEN 1 ELSE 0 END) AS overheating, "
        "SUM(water_added_litres) AS water_added_litres "
        "FROM windrow_turnings WHERE status = 'recorded'"
    )
    if row is None:
        return {"turnings": 0, "sanitising": 0, "overheating": 0, "compliance_bp": 0}
    turnings = row_int(row, "turnings")
    sanitising = _sum_int(row, "sanitising")
    overheating = _sum_int(row, "overheating")
    water = _sum_int(row, "water_added_litres")
    return {
        "turnings": turnings,
        "sanitising": sanitising,
        "overheating": overheating,
        "water_added_litres": water,
        "compliance_bp": ratio_bp(sanitising, turnings),
    }


def screening_summary(store: Store) -> dict[str, object]:
    """Screening totals and fine yield across recorded screenings."""
    row = store.query_one(
        "SELECT COUNT(*) AS screenings, SUM(input_kg) AS input_kg, "
        "SUM(fine_kg) AS fine_kg, SUM(oversize_kg) AS oversize_kg, "
        "SUM(reject_kg) AS reject_kg FROM compost_screenings WHERE status = 'recorded'"
    )
    if row is None or row["input_kg"] is None:
        return {"screenings": 0, "input_kg": 0, "fine_kg": 0, "fine_yield_bp": 0}
    input_kg = row_int(row, "input_kg")
    fine_kg = row_int(row, "fine_kg")
    return {
        "screenings": row_int(row, "screenings"),
        "input_kg": input_kg,
        "fine_kg": fine_kg,
        "oversize_kg": row_int(row, "oversize_kg"),
        "reject_kg": row_int(row, "reject_kg"),
        "loss_kg": input_kg - fine_kg - row_int(row, "oversize_kg") - row_int(row, "reject_kg"),
        "fine_yield_bp": ratio_bp(fine_kg, input_kg),
    }


def quality_summary(store: Store) -> dict[str, object]:
    """Quality test counts by pathogen result, mean germination."""
    rows = store.query(
        "SELECT pathogen_result, COUNT(*) AS tests, SUM(germination_bp) AS germination_sum "
        "FROM compost_quality_tests WHERE status = 'recorded' "
        "GROUP BY pathogen_result ORDER BY pathogen_result"
    )
    by_result: dict[str, int] = {}
    tests = 0
    germination_sum = 0
    for row in rows:
        by_result[str(row["pathogen_result"])] = row_int(row, "tests")
        tests += row_int(row, "tests")
        germination_sum += row_int(row, "germination_sum")
    return {
        "tests": tests,
        "by_pathogen_result": by_result,
        "mean_germination_bp": div_half_up(germination_sum, tests) if tests else 0,
    }


def digestate_standings(store: Store) -> list[dict[str, object]]:
    """Live digestate tanks by fill share, fullest first."""
    rows = store.query(
        "SELECT id, code, label, facility_id, capacity_litres, current_litres, "
        "solids_bp, status FROM digestate_tanks WHERE status != 'retired' "
        "ORDER BY code, id"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        capacity = row_int(row, "capacity_litres")
        current = row_int(row, "current_litres")
        result.append(
            {
                "tank_id": row_int(row, "id"),
                "code": str(row["code"]),
                "label": str(row["label"]),
                "facility_id": row_int(row, "facility_id"),
                "status": str(row["status"]),
                "capacity_litres": capacity,
                "current_litres": current,
                "headroom_litres": capacity - current,
                "fill_bp": digestate_fill_bp(capacity, current),
                "standing": digestate_standing(capacity, current),
                "solids_bp": row_int(row, "solids_bp"),
            }
        )
    result.sort(key=lambda item: (-row_int(item, "fill_bp"), str(item["code"])))
    return result


def biogas_summary(store: Store) -> dict[str, object]:
    """Biogas flow, methane and energy across recorded readings."""
    row = store.query_one(
        "SELECT COUNT(*) AS readings, SUM(flow_m3) AS flow_m3, "
        "SUM(flow_m3 * methane_bp) AS methane_weighted, "
        "SUM(CASE WHEN methane_bp < 3500 THEN 1 ELSE 0 END) AS flare_readings "
        "FROM biogas_readings WHERE status = 'recorded'"
    )
    if row is None or row["flow_m3"] is None:
        return {"readings": 0, "flow_m3": 0, "methane_m3": 0, "energy_kwh": 0}
    flow_m3 = row_int(row, "flow_m3")
    methane_m3 = div_half_up(row_int(row, "methane_weighted"), 10000)
    return {
        "readings": row_int(row, "readings"),
        "flow_m3": flow_m3,
        "methane_m3": methane_m3,
        "mean_methane_bp": div_half_up(row_int(row, "methane_weighted"), flow_m3) if flow_m3 else 0,
        "energy_kwh": methane_m3 * 10,
        "flare_readings": _sum_int(row, "flare_readings"),
    }


def dispatch_by_grade(store: Store) -> list[dict[str, object]]:
    """Dispatch weight and value by grade, cancelled excluded."""
    rows = store.query(
        "SELECT grade, COUNT(*) AS dispatches, SUM(kg) AS kg, "
        "SUM(total_cents) AS total_cents FROM compost_dispatches "
        "WHERE status != 'cancelled' GROUP BY grade ORDER BY grade"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        kg = row_int(row, "kg")
        total = row_int(row, "total_cents")
        result.append(
            {
                "grade": str(row["grade"]),
                "dispatches": row_int(row, "dispatches"),
                "kg": kg,
                "total_cents": total,
                "mean_cents_per_tonne": div_half_up(total * 1000, kg) if kg else 0,
            }
        )
    return result


def organics_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined organics report for the pad, tanks and dispatch."""
    require_date("on_date", on_date)
    windrows = windrow_standings(store, registry, on_date=on_date)
    tanks = digestate_standings(store)
    return {
        "on_date": on_date,
        "feedstock_by_kind": feedstock_by_kind(store),
        "windrows": windrows,
        "live_windrows": len(windrows),
        "windrow_kg": sum(row_int(row, "current_kg") for row in windrows),
        "turning": turning_compliance(store),
        "screening": screening_summary(store),
        "quality": quality_summary(store),
        "digestate_tanks": tanks,
        "digestate_litres": sum(row_int(row, "current_litres") for row in tanks),
        "biogas": biogas_summary(store),
        "dispatch_by_grade": dispatch_by_grade(store),
    }
