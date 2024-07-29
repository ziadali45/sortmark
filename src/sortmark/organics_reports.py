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
    sanitising = row_int(row, "sanitising") if row["sanitising"] is not None else 0
    overheating = row_int(row, "overheating") if row["overheating"] is not None else 0
    water = row_int(row, "water_added_litres") if row["water_added_litres"] is not None else 0
    return {
        "turnings": turnings,
        "sanitising": sanitising,
        "overheating": overheating,
        "water_added_litres": water,
        "compliance_bp": ratio_bp(sanitising, turnings),
    }
