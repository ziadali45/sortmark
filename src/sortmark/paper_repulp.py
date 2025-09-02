"""Paper repulping: screening a charged batch into fibre."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative
from sortmark.paper import (
    dry_weight_g,
    fibre_yield_bp,
    reject_disposal_cents,
    repulp_loss_bp,
    require_bp,
    validate_repulp_balance,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date

check_facility = require_at_facility


def run_repulp(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    pulper_batch_id: int,
    run_on: str,
    operator: str,
    fibre_lot_code: str,
    reject_code: str,
    destination: str,
    fibre_g: int,
    reject_g: int,
    loss_g: int,
    moisture_bp: int = 0,
    brightness_bp: int = 0,
    disposal_cents_per_tonne: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Screen a charged pulper batch into fibre and rejects.

    Outputs must sum to the batch input exactly: accepted
    fibre, screened rejects and process loss account for every
    gram charged. The fibre lot opens with the fibre weight as
    stock, the reject load waits pending removal priced at the
    disposal rate, and the batch completes, all in one
    transaction. Yield and loss shares are reported floored.
    """
    require_date("run_on", run_on)
    require_bp("moisture_bp", moisture_bp)
    require_bp("brightness_bp", brightness_bp)
    require_non_negative("disposal_cents_per_tonne", disposal_cents_per_tonne)
    with store.transaction():
        batch = get_record(store, registry, "pulper-batch", pulper_batch_id)
        check_facility(batch, facility_id, "batch")
        if str(batch["status"]) != "charged":
            raise ConflictError(f"batch {batch['code']} is {batch['status']}")
        input_g = row_int(batch, "input_g")
        validate_repulp_balance(input_g, fibre_g, reject_g, loss_g)
        bale = get_record(store, registry, "paper-bale", row_int(batch, "bale_id"))
        lot = create_record(
            store,
            registry,
            "fibre-lot",
            {
                "code": fibre_lot_code,
                "facility_id": facility_id,
                "grade_id": row_int(bale, "grade_id"),
                "pulper_batch_id": pulper_batch_id,
                "produced_on": run_on,
                "net_g": fibre_g,
                "dry_g": dry_weight_g(fibre_g, moisture_bp),
                "stock_g": fibre_g,
                "moisture_bp": moisture_bp,
                "brightness_bp": brightness_bp,
            },
            actor=actor,
        )
        run = create_record(
            store,
            registry,
            "repulp-run",
            {
                "code": code,
                "facility_id": facility_id,
                "pulper_batch_id": pulper_batch_id,
                "fibre_lot_id": row_int(lot, "id"),
                "run_on": run_on,
                "operator": operator,
                "input_g": input_g,
                "fibre_g": fibre_g,
                "reject_g": reject_g,
                "loss_g": loss_g,
                "yield_bp": fibre_yield_bp(fibre_g, input_g),
            },
            actor=actor,
        )
        reject = create_record(
            store,
            registry,
            "reject-load",
            {
                "code": reject_code,
                "facility_id": facility_id,
                "repulp_run_id": row_int(run, "id"),
                "destination": destination,
                "removed_on": run_on,
                "net_g": reject_g,
                "moisture_bp": moisture_bp,
                "disposal_cents": reject_disposal_cents(reject_g, disposal_cents_per_tonne),
            },
            actor=actor,
        )
        batch = transition_record(
            store, registry, "pulper-batch", pulper_batch_id, "completed", actor=actor
        )
    return {
        "run": run,
        "batch": batch,
        "fibre_lot": lot,
        "reject_load": reject,
        "yield_bp": fibre_yield_bp(fibre_g, input_g),
        "loss_bp": repulp_loss_bp(reject_g, loss_g, input_g),
    }
