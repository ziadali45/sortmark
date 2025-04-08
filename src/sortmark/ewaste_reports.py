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


def battery_lots_by_chemistry(store: Store) -> list[dict[str, object]]:
    """Battery units, grams and fees by chemistry and hazard."""
    rows = store.query(
        "SELECT chemistry, hazard_class, status, COUNT(*) AS lots, "
        "SUM(units) AS units, SUM(grams) AS grams, "
        "SUM(damaged_units) AS damaged_units, SUM(total_cents) AS total_cents "
        "FROM battery_lots GROUP BY chemistry, hazard_class, status "
        "ORDER BY chemistry, hazard_class, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        units = row_int(row, "units")
        damaged = row_int(row, "damaged_units")
        result.append(
            {
                "chemistry": str(row["chemistry"]),
                "hazard_class": str(row["hazard_class"]),
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "units": units,
                "grams": row_int(row, "grams"),
                "damaged_units": damaged,
                "damaged_share_bp": ratio_bp(damaged, units),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def cable_lots_by_type(store: Store) -> list[dict[str, object]]:
    """Cable grams, copper content and value by type and status."""
    rows = store.query(
        "SELECT cable_type, status, COUNT(*) AS lots, SUM(grams) AS grams, "
        "SUM(grams * copper_bp) AS copper_weighted, "
        "SUM(total_cents) AS total_cents "
        "FROM cable_lots GROUP BY cable_type, status ORDER BY cable_type, status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        result.append(
            {
                "cable_type": str(row["cable_type"]),
                "status": str(row["status"]),
                "lots": row_int(row, "lots"),
                "grams": grams,
                "copper_grams": div_half_up(row_int(row, "copper_weighted"), 10000),
                "mean_copper_bp": (
                    div_half_up(row_int(row, "copper_weighted"), grams) if grams else 0
                ),
                "total_cents": row_int(row, "total_cents"),
            }
        )
    return result


def hazardous_by_kind(store: Store) -> list[dict[str, object]]:
    """Hazardous units, grams and disposal cost by kind/status."""
    rows = store.query(
        "SELECT kind, status, COUNT(*) AS lots, SUM(units) AS units, "
        "SUM(grams) AS grams, SUM(total_cents) AS total_cents "
        "FROM hazardous_components GROUP BY kind, status ORDER BY kind, status"
    )
    return [
        {
            "kind": str(row["kind"]),
            "status": str(row["status"]),
            "lots": row_int(row, "lots"),
            "units": row_int(row, "units"),
            "grams": row_int(row, "grams"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]


def shipments_by_status(store: Store) -> list[dict[str, object]]:
    """Shipment grams, gross and net value by status."""
    rows = store.query(
        "SELECT status, COUNT(*) AS shipments, SUM(grams) AS grams, "
        "SUM(value_cents) AS value_cents, SUM(freight_cents) AS freight_cents, "
        "SUM(total_cents) AS total_cents "
        "FROM ewaste_shipments GROUP BY status ORDER BY status"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        grams = row_int(row, "grams")
        value = row_int(row, "value_cents")
        result.append(
            {
                "status": str(row["status"]),
                "shipments": row_int(row, "shipments"),
                "grams": grams,
                "value_cents": value,
                "freight_cents": row_int(row, "freight_cents"),
                "total_cents": row_int(row, "total_cents"),
                "value_cents_per_kg": div_half_up(value * 1000, grams) if grams else 0,
            }
        )
    return result


def destruction_summary(store: Store) -> dict[str, object]:
    """Issued destruction certificates: units and fees by method."""
    rows = store.query(
        "SELECT method, COUNT(*) AS certs, SUM(units) AS units, "
        "SUM(total_cents) AS total_cents FROM data_destruction_certs "
        "WHERE status = 'issued' GROUP BY method ORDER BY method"
    )
    by_method = [
        {
            "method": str(row["method"]),
            "certs": row_int(row, "certs"),
            "units": row_int(row, "units"),
            "total_cents": row_int(row, "total_cents"),
        }
        for row in rows
    ]
    return {
        "by_method": by_method,
        "certs": sum(row_int(row, "certs") for row in by_method),
        "units": sum(row_int(row, "units") for row in by_method),
        "total_cents": sum(row_int(row, "total_cents") for row in by_method),
    }


def open_intakes(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Received and quarantined intakes awaiting a gate verdict."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id, code, label, facility_id, category, received_on, units, "
        "gross_grams, data_bearing_units, status FROM device_intakes "
        "WHERE status IN ('received', 'quarantined') ORDER BY received_on, id"
    )
    return [
        {
            "intake_id": row_int(row, "id"),
            "code": str(row["code"]),
            "label": str(row["label"]),
            "facility_id": row_int(row, "facility_id"),
            "category": str(row["category"]),
            "received_on": str(row["received_on"]),
            "days_waiting": days_between(
                "received_on", str(row["received_on"]), "on_date", on_date
            ),
            "units": row_int(row, "units"),
            "gross_grams": row_int(row, "gross_grams"),
            "data_bearing_units": row_int(row, "data_bearing_units"),
            "status": str(row["status"]),
        }
        for row in rows
    ]


def ewaste_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined e-waste report for intakes, lots and shipments."""
    require_date("on_date", on_date)
    intakes = intakes_by_category(store)
    boards = board_lots_by_grade(store)
    batteries = battery_lots_by_chemistry(store)
    waiting = open_intakes(store, on_date=on_date)
    return {
        "on_date": on_date,
        "intakes_by_category": intakes,
        "intake_grams": sum(row_int(row, "gross_grams") for row in intakes),
        "dismantle": dismantle_summary(store),
        "board_lots_by_grade": boards,
        "board_grams": sum(
            row_int(row, "grams") for row in boards if str(row["status"]) == "stored"
        ),
        "battery_lots_by_chemistry": batteries,
        "quarantined_battery_lots": sum(
            row_int(row, "lots") for row in batteries if str(row["status"]) == "quarantined"
        ),
        "cable_lots_by_type": cable_lots_by_type(store),
        "hazardous_by_kind": hazardous_by_kind(store),
        "shipments_by_status": shipments_by_status(store),
        "destruction": destruction_summary(store),
        "open_intakes": waiting,
        "open_intake_count": len(waiting),
    }
