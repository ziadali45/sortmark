"""Plastics operations: washing, flaking, extrusion, shipments.

Each operation checks status and facility inside the same
transaction as its writes and audit rows, so a bale cannot
be washed twice, flake cannot be made from a rejected bale,
and a pellet price is the resin price that was active when
the lot was produced. Pure rules live in
:mod:`sortmark.plastics`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_positive
from sortmark.plastics import (
    throughput_kg_per_hour,
    wash_loss_bp,
    wash_loss_kg,
    wash_yield_bp,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def _bale_in_status(
    store: Store,
    registry: SpecRegistry,
    bale_id: int,
    facility_id: int,
    statuses: tuple[str, ...],
) -> dict[str, object]:
    """Fetch a bale at the facility in one of the given statuses."""
    bale = get_record(store, registry, "plastic-bale", bale_id)
    require_at_facility(bale, facility_id, "plastic bale")
    if str(bale["status"]) not in statuses:
        raise ConflictError(f"plastic bale {bale['code']} is {bale['status']}")
    return bale


def record_wash_run(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bale_id: int,
    run_on: str,
    input_kg: int,
    washed_kg: int,
    minutes: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Wash a graded bale, recording loss and throughput.

    Input cannot pass the bale net weight, washed output
    cannot pass the input, and the bale moves to washed in
    the same transaction, so a bale is washed exactly once
    and its loss is the remainder nobody claimed.
    """
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    require_positive("minutes", minutes)
    loss_kg = wash_loss_kg(input_kg, washed_kg)
    loss_bp = wash_loss_bp(input_kg, washed_kg)
    throughput = throughput_kg_per_hour(input_kg, minutes)
    with store.transaction():
        bale = _bale_in_status(store, registry, bale_id, facility_id, ("graded",))
        if input_kg > row_int(bale, "net_kg"):
            raise ConflictError(
                f"plastic bale {bale['code']} nets {row_int(bale, 'net_kg')} kg, "
                f"cannot wash {input_kg}"
            )
        run = create_record(
            store,
            registry,
            "wash-line-run",
            {
                "code": code,
                "facility_id": facility_id,
                "bale_id": bale_id,
                "run_on": run_on,
                "input_kg": input_kg,
                "washed_kg": washed_kg,
                "loss_kg": loss_kg,
                "minutes": minutes,
                "loss_bp": loss_bp,
                "throughput_kg_per_hour": throughput,
            },
            actor=actor,
        )
        bale = transition_record(store, registry, "plastic-bale", bale_id, "washed", actor=actor)
    return {
        "run": run,
        "bale": bale,
        "washed_kg": washed_kg,
        "loss_kg": loss_kg,
        "loss_bp": loss_bp,
        "yield_bp": wash_yield_bp(input_kg, washed_kg),
        "throughput_kg_per_hour": throughput,
    }


def void_wash_run(
    store: Store,
    registry: SpecRegistry,
    run_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a wash run, returning its bale to graded.

    The void and the bale transition land together, so a
    bale never stays washed by a run that no longer counts.
    A bale already processed cannot be reopened by voiding.
    """
    with store.transaction():
        run = get_record(store, registry, "wash-line-run", run_id)
        if str(run["status"]) == "void":
            raise ConflictError(f"wash run {run['code']} is already void")
        bale_id = row_int(run, "bale_id")
        bale = get_record(store, registry, "plastic-bale", bale_id)
        if str(bale["status"]) != "washed":
            raise ConflictError(f"plastic bale {bale['code']} is {bale['status']}")
        voided = transition_record(store, registry, "wash-line-run", run_id, "void", actor=actor)
        bale = transition_record(store, registry, "plastic-bale", bale_id, "graded", actor=actor)
    return {"run": voided, "bale": bale, "input_kg": row_int(run, "input_kg")}
