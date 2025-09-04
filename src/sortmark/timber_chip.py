"""Timber chipping run: screening a batch into chip and mulch."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber import (
    chip_loss_bp,
    chip_yield_bp,
    dry_weight_g,
    mulch_yield_bp,
    require_bp,
    validate_chip_balance,
)
from sortmark.transitions import transition_record
from sortmark.validation import require_date

check_facility = require_at_facility


def run_chip(
    store: Store,
    registry: SpecRegistry,
    *,
    facility_id: int,
    chip_batch_id: int,
    run_on: str,
    chip_lot_code: str,
    mulch_lot_code: str,
    chip_g: int,
    mulch_g: int,
    fines_g: int,
    loss_g: int,
    moisture_bp: int = 0,
    ash_bp: int = 0,
    colour: str = "natural",
    actor: str = "cli",
) -> dict[str, object]:
    """Screen a chipping batch into chip and mulch lots.

    Outputs must sum to the batch input exactly: accepted
    chip, mulch, fines and process loss account for every
    gram fed in. Only clean wood may become mulch, so a
    painted or treated lot with a mulch output is refused.
    Both stock lots open with their output weight as stock
    and the batch completes, all in one transaction. Chip
    and mulch yields and the loss share are reported floored.
    """
    require_date("run_on", run_on)
    require_bp("moisture_bp", moisture_bp)
    require_bp("ash_bp", ash_bp)
    with store.transaction():
        batch = get_record(store, registry, "chip-batch", chip_batch_id)
        check_facility(batch, facility_id, "batch")
        if str(batch["status"]) != "chipping":
            raise ConflictError(f"batch {batch['code']} is {batch['status']}")
        input_g = row_int(batch, "input_g")
        validate_chip_balance(input_g, chip_g, mulch_g, fines_g, loss_g)
        lot = get_record(store, registry, "timber-lot", row_int(batch, "lot_id"))
        if mulch_g > 0 and str(lot["grade_band"]) != "clean":
            raise ConflictError(f"lot {lot['code']} is {lot['grade_band']}, not mulch grade")
        source_id = row_int(lot, "source_id")
        chip_lot = create_record(
            store,
            registry,
            "chip-lot",
            {
                "code": chip_lot_code,
                "facility_id": facility_id,
                "source_id": source_id,
                "chip_batch_id": chip_batch_id,
                "produced_on": run_on,
                "net_g": chip_g,
                "dry_g": dry_weight_g(chip_g, moisture_bp),
                "stock_g": chip_g,
                "moisture_bp": moisture_bp,
                "ash_bp": ash_bp,
            },
            actor=actor,
        )
        mulch_lot = create_record(
            store,
            registry,
            "mulch-lot",
            {
                "code": mulch_lot_code,
                "facility_id": facility_id,
                "source_id": source_id,
                "chip_batch_id": chip_batch_id,
                "produced_on": run_on,
                "net_g": mulch_g,
                "dry_g": dry_weight_g(mulch_g, moisture_bp),
                "stock_g": mulch_g,
                "moisture_bp": moisture_bp,
                "colour": colour,
            },
            actor=actor,
        )
        batch = transition_record(
            store, registry, "chip-batch", chip_batch_id, "completed", actor=actor
        )
    return {
        "batch": batch,
        "chip_lot": chip_lot,
        "mulch_lot": mulch_lot,
        "chip_yield_bp": chip_yield_bp(chip_g, input_g),
        "mulch_yield_bp": mulch_yield_bp(mulch_g, input_g),
        "loss_bp": chip_loss_bp(fines_g, loss_g, input_g),
    }
