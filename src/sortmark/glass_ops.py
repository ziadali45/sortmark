"""Glass cullet operations: lots, sorting, checks, feed, shipments.

Every operation checks and writes in one transaction, with audit
rows from the record engine, so stock, status and price can
never drift apart. Pure rules live in :mod:`sortmark.glass`;
reports live in :mod:`sortmark.glass_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.glass import (
    bunker_headroom_kg,
    purity_standing,
    require_bp,
    sorter_reject_bp,
    sorter_yield_bp,
    stock_after_kg,
    validate_sort_balance,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def check_facility(row: dict[str, object], facility_id: int, kind: str) -> None:
    if row_int(row, "facility_id") != facility_id:
        raise ConflictError(f"{kind} {row['code']} is at another facility")


def run_colour_sort(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    bunker_id: int,
    run_on: str,
    operator: str,
    target_colour: str,
    input_kg: int,
    accepted_kg: int,
    reject_kg: int,
    fines_kg: int,
    purity_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Run an accepted lot over the optical sorter into a bunker.

    Outputs must sum to the input exactly, the bunker must hold
    the target colour (a mixed bunker takes any colour) and have
    headroom for the accepted weight. The lot processed weight,
    the bunker stock and the run record land in one transaction;
    a lot sorted to its last kilogram moves to processed.
    """
    require_date("run_on", run_on)
    validate_sort_balance(input_kg, accepted_kg, reject_kg, fines_kg)
    require_bp("purity_bp", purity_bp)
    if target_colour not in ("clear", "green", "amber"):
        raise ValidationError(f"unknown target colour {target_colour}")
    with store.transaction():
        lot = get_record(store, registry, "cullet-lot", lot_id)
        check_facility(lot, facility_id, "lot")
        if str(lot["status"]) != "accepted":
            raise ConflictError(f"lot {lot['code']} is {lot['status']}")
        remaining = row_int(lot, "net_kg") - row_int(lot, "processed_kg")
        if input_kg > remaining:
            raise ConflictError(
                f"lot {lot['code']} has {remaining} kg left, cannot sort {input_kg}"
            )
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        check_facility(bunker, facility_id, "bunker")
        if str(bunker["status"]) != "open":
            raise ConflictError(f"bunker {bunker['code']} is {bunker['status']}")
        if str(bunker["colour"]) not in (target_colour, "mixed"):
            raise ConflictError(
                f"bunker {bunker['code']} holds {bunker['colour']}, not {target_colour}"
            )
        headroom = bunker_headroom_kg(row_int(bunker, "capacity_kg"), row_int(bunker, "stock_kg"))
        if accepted_kg > headroom:
            raise ConflictError(
                f"bunker {bunker['code']} has {headroom} kg headroom, cannot take {accepted_kg}"
            )
        run = create_record(
            store,
            registry,
            "colour-sort-run",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "bunker_id": bunker_id,
                "run_on": run_on,
                "operator": operator,
                "target_colour": target_colour,
                "input_kg": input_kg,
                "accepted_kg": accepted_kg,
                "reject_kg": reject_kg,
                "fines_kg": fines_kg,
                "purity_bp": purity_bp,
            },
            actor=actor,
        )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(row_int(bunker, "stock_kg"), accepted_kg, 0)},
            actor=actor,
        )
        processed = row_int(lot, "processed_kg") + input_kg
        lot = update_record(
            store, registry, "cullet-lot", lot_id, {"processed_kg": processed}, actor=actor
        )
        if processed == row_int(lot, "net_kg"):
            lot = transition_record(store, registry, "cullet-lot", lot_id, "processed", actor=actor)
    return {
        "run": run,
        "lot": lot,
        "bunker": bunker,
        "yield_bp": sorter_yield_bp(accepted_kg, input_kg),
        "reject_bp": sorter_reject_bp(reject_kg, fines_kg, input_kg),
        "purity_standing": purity_standing(purity_bp),
    }
