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
from sortmark.money import require_non_negative, require_positive
from sortmark.plastics import (
    dry_flake_kg,
    extrusion_scrap_kg,
    extrusion_yield_bp,
    fines_share_bp,
    flake_value_cents,
    flake_waste_kg,
    flake_yield_bp,
    throughput_kg_per_hour,
    wash_loss_bp,
    wash_loss_kg,
    wash_yield_bp,
)
from sortmark.plastics_dispatch import dispatch_plastic_shipment as dispatch_plastic_shipment
from sortmark.plastics_dispatch import plan_plastic_shipment as plan_plastic_shipment
from sortmark.plastics_pellets import produce_pellet_lot as produce_pellet_lot
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp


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


def produce_flake_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bale_id: int,
    produced_on: str,
    input_kg: int,
    flake_kg: int,
    fines_kg: int,
    moisture_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Flake a washed bale into a stored flake batch.

    Yield, fines, waste and dry weight are derived, the resin
    flake price is snapshotted, and the bale moves to processed
    in the same transaction: washed kg are flaked exactly once.
    """
    require_date("produced_on", produced_on)
    require_positive("input_kg", input_kg)
    require_positive("flake_kg", flake_kg)
    require_non_negative("fines_kg", fines_kg)
    require_percent_bp("moisture_bp", moisture_bp)
    waste_kg = flake_waste_kg(input_kg, flake_kg, fines_kg)
    yield_bp = flake_yield_bp(input_kg, flake_kg)
    with store.transaction():
        bale = _bale_in_status(store, registry, bale_id, facility_id, ("washed",))
        if input_kg > row_int(bale, "net_kg"):
            raise ConflictError(
                f"plastic bale {bale['code']} nets {row_int(bale, 'net_kg')} kg, "
                f"cannot flake {input_kg}"
            )
        resin = get_record(store, registry, "resin-type", row_int(bale, "resin_id"))
        price = row_int(resin, "flake_price_cents_per_kg")
        total = flake_value_cents(flake_kg, price)
        batch = create_record(
            store,
            registry,
            "flake-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "bale_id": bale_id,
                "produced_on": produced_on,
                "input_kg": input_kg,
                "flake_kg": flake_kg,
                "fines_kg": fines_kg,
                "waste_kg": waste_kg,
                "yield_bp": yield_bp,
                "moisture_bp": moisture_bp,
                "price_cents_per_kg": price,
                "total_cents": total,
            },
            actor=actor,
        )
        batch = transition_record(
            store, registry, "flake-batch", row_int(batch, "id"), "stored", actor=actor
        )
        bale = transition_record(store, registry, "plastic-bale", bale_id, "processed", actor=actor)
    return {
        "batch": batch,
        "bale": bale,
        "flake_kg": flake_kg,
        "fines_kg": fines_kg,
        "waste_kg": waste_kg,
        "yield_bp": yield_bp,
        "fines_share_bp": fines_share_bp(input_kg, fines_kg),
        "dry_flake_kg": dry_flake_kg(flake_kg, moisture_bp),
        "price_cents_per_kg": price,
        "total_cents": total,
    }


def record_extrusion_run(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    flake_batch_id: int,
    run_on: str,
    input_kg: int,
    pellet_kg: int,
    minutes: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Extrude a stored flake batch into pellet kilograms.

    Input cannot pass the flake held, pellets cannot pass the
    input, and the batch moves to extruded in the same
    transaction, so a batch is extruded exactly once."""
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    require_positive("pellet_kg", pellet_kg)
    require_positive("minutes", minutes)
    scrap_kg = extrusion_scrap_kg(input_kg, pellet_kg)
    yield_bp = extrusion_yield_bp(input_kg, pellet_kg)
    throughput = throughput_kg_per_hour(input_kg, minutes)
    with store.transaction():
        batch = get_record(store, registry, "flake-batch", flake_batch_id)
        require_at_facility(batch, facility_id, "flake batch")
        if str(batch["status"]) != "stored":
            raise ConflictError(f"flake batch {batch['code']} is {batch['status']}")
        if input_kg > row_int(batch, "flake_kg"):
            raise ConflictError(
                f"flake batch {batch['code']} holds {row_int(batch, 'flake_kg')} kg, "
                f"cannot extrude {input_kg}"
            )
        run = create_record(
            store,
            registry,
            "extrusion-run",
            {
                "code": code,
                "facility_id": facility_id,
                "flake_batch_id": flake_batch_id,
                "run_on": run_on,
                "input_kg": input_kg,
                "pellet_kg": pellet_kg,
                "scrap_kg": scrap_kg,
                "minutes": minutes,
                "yield_bp": yield_bp,
                "throughput_kg_per_hour": throughput,
            },
            actor=actor,
        )
        batch = transition_record(
            store, registry, "flake-batch", flake_batch_id, "extruded", actor=actor
        )
    return {
        "run": run,
        "batch": batch,
        "pellet_kg": pellet_kg,
        "scrap_kg": scrap_kg,
        "yield_bp": yield_bp,
        "throughput_kg_per_hour": throughput,
    }
