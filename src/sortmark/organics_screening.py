"""Compost finishing: quality tests, maturity and screening.

Checks and writes share one transaction so a pathogen
failure sends a mature windrow back to curing and a
screening cannot yield more than went in. Feedstock and
windrow operations live in :mod:`sortmark.organics`, which
re-exports these operations.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.organics_rules import (
    maturity_grade,
    maturity_points,
    screening_shares_bp,
    windrow_age_days,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def record_quality_test(
    store: Store,
    registry: SpecRegistry,
    windrow_id: int,
    *,
    code: str,
    tested_on: str,
    tester: str,
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
    pathogen_result: str = "pending",
    actor: str = "cli",
) -> dict[str, object]:
    """Record a compost quality test against a windrow.

    A pathogen failure on a mature windrow sends it back to
    curing in the same transaction: material that failed
    cannot stay marked ready to screen and sell.
    """
    require_date("tested_on", tested_on)
    grade = maturity_grade(
        moisture_bp, organic_matter_bp, germination_bp, stability_index, pathogen_result
    )
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) in ("forming", "closed", "screened"):
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        test = create_record(
            store,
            registry,
            "compost-quality-test",
            {
                "code": code,
                "windrow_id": windrow_id,
                "tested_on": tested_on,
                "tester": tester,
                "moisture_bp": moisture_bp,
                "organic_matter_bp": organic_matter_bp,
                "germination_bp": germination_bp,
                "stability_index": stability_index,
                "pathogen_result": pathogen_result,
            },
            actor=actor,
        )
        windrow_status = str(windrow["status"])
        if grade == "reject" and windrow_status == "mature":
            windrow = transition_record(
                store, registry, "windrow", windrow_id, "curing", actor=actor
            )
            windrow_status = str(windrow["status"])
    return {
        "test": test,
        "grade": grade,
        "points": maturity_points(moisture_bp, organic_matter_bp, germination_bp, stability_index),
        "windrow_status": windrow_status,
    }


def mature_windrow(
    store: Store, registry: SpecRegistry, windrow_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Mark a curing windrow mature at eight weeks or older."""
    require_date("on_date", on_date)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "curing":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        age = windrow_age_days(str(windrow["formed_on"]), on_date)
        if age < 56:
            raise ConflictError(f"windrow {windrow['code']} is {age} days old, mature at 56")
        updated = transition_record(store, registry, "windrow", windrow_id, "mature", actor=actor)
    return {"windrow": updated, "age_days": age}


def record_screening(
    store: Store,
    registry: SpecRegistry,
    windrow_id: int,
    *,
    code: str,
    screened_on: str,
    operator: str,
    input_kg: int,
    fine_kg: int,
    oversize_kg: int,
    reject_kg: int,
    screen_mm: int = 10,
    actor: str = "cli",
) -> dict[str, object]:
    """Screen a mature windrow and restate what remains.

    Outputs cannot exceed input, and input cannot exceed what
    the windrow holds. The windrow keeps the fine and
    oversize fractions; reject and screening loss leave the
    pad in the same transaction.
    """
    require_date("screened_on", screened_on)
    shares = screening_shares_bp(input_kg, fine_kg, oversize_kg, reject_kg)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "mature":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        current_kg = row_int(windrow, "current_kg")
        if input_kg > current_kg:
            raise ConflictError(
                f"windrow {windrow['code']} holds {current_kg} kg, cannot screen {input_kg}"
            )
        screening = create_record(
            store,
            registry,
            "compost-screening",
            {
                "code": code,
                "windrow_id": windrow_id,
                "screened_on": screened_on,
                "operator": operator,
                "input_kg": input_kg,
                "fine_kg": fine_kg,
                "oversize_kg": oversize_kg,
                "reject_kg": reject_kg,
                "screen_mm": screen_mm,
            },
            actor=actor,
        )
        remaining = current_kg - reject_kg - int(str(shares["loss_kg"]))
        update_record(
            store, registry, "windrow", windrow_id, {"current_kg": remaining}, actor=actor
        )
        updated = transition_record(store, registry, "windrow", windrow_id, "screened", actor=actor)
    return {"screening": screening, "windrow": updated, "shares": shares, "remaining_kg": remaining}
