"""Compost finishing: quality tests, maturity and screening.

Checks and writes share one transaction so a pathogen
failure sends a mature windrow back to curing and a
screening cannot yield more than went in. Feedstock and
windrow operations live in :mod:`sortmark.organics`, which
re-exports these operations.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.organics_rules import maturity_grade, maturity_points, windrow_age_days
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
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
