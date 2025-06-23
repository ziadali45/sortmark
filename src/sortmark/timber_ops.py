"""Timber operations: lots, contamination checks, chipping.

Every operation checks and writes in one transaction, with
audit rows from the record engine, so stock, status and price
can never drift apart. Pure rules live in
:mod:`sortmark.timber`; reports live in
:mod:`sortmark.timber_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber import (
    chip_loss_bp,
    chip_yield_bp,
    contamination_bp_from_sample,
    dry_weight_g,
    grade_band_allowed,
    lot_purchase_cents,
    lot_verdict,
    moisture_bp_from_sample,
    mulch_yield_bp,
    net_weight_g,
    require_bp,
    timber_grade_band,
    validate_chip_balance,
)
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

check_facility = require_at_facility


def receive_timber_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    supplier: str,
    received_on: str,
    gross_g: int,
    tare_g: int = 0,
    moisture_bp: int = 0,
    contamination_bp: int = 0,
    paint_bp: int = 0,
    treatment_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound lot and judge it against its source.

    Net and dry weights are derived exactly from gross, tare
    and moisture, and the source must be active at this
    facility. A lot past a source limit, or in a grade band
    the source does not tolerate, is rejected in the same
    transaction that records it, so a rejected lot is
    evidence, not a rumour; a marginal lot is accepted but
    named as marginal, with its purchase value corrected to
    the source target moisture.
    """
    require_date("received_on", received_on)
    net_g = net_weight_g(gross_g, tare_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("contamination_bp", contamination_bp)
    grade_band = timber_grade_band(paint_bp, treatment_bp)
    with store.transaction():
        source = get_record(store, registry, "timber-source", source_id)
        check_facility(source, facility_id, "source")
        if str(source["status"]) != "active":
            raise ConflictError(f"source {source['code']} is {source['status']}")
        verdict = lot_verdict(
            moisture_bp,
            contamination_bp,
            row_int(source, "moisture_limit_bp"),
            row_int(source, "contamination_limit_bp"),
        )
        if not grade_band_allowed(grade_band, str(source["max_grade_band"])):
            verdict = "rejected"
        lot = create_record(
            store,
            registry,
            "timber-lot",
            {
                "code": code,
                "facility_id": facility_id,
                "source_id": source_id,
                "supplier": supplier,
                "received_on": received_on,
                "gross_g": gross_g,
                "tare_g": tare_g,
                "net_g": net_g,
                "dry_g": dry_weight_g(net_g, moisture_bp),
                "moisture_bp": moisture_bp,
                "contamination_bp": contamination_bp,
                "paint_bp": paint_bp,
                "treatment_bp": treatment_bp,
                "grade_band": grade_band,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        lot = transition_record(
            store, registry, "timber-lot", row_int(lot, "id"), outcome, actor=actor
        )
    return {
        "lot": lot,
        "verdict": verdict,
        "grade_band": grade_band,
        "purchase_cents": lot_purchase_cents(
            net_g,
            moisture_bp,
            row_int(source, "target_moisture_bp"),
            row_int(source, "base_price_cents_per_tonne"),
        ),
    }


def record_contamination_check(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    checked_on: str,
    tester: str,
    sample_wet_g: int,
    sample_dry_g: int,
    contaminant_g: int = 0,
    lot_id: int | None = None,
    chip_lot_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a picked-sample check against a lot or chip lot.

    A check must name a timber lot, a chip lot, or both, at
    this facility. Moisture and contamination are computed
    from the sample weights, never typed in. On a lot it
    restates moisture, contamination and dry weight in the
    same transaction, and a result past either source limit
    rejects an accepted lot: wood bought as clean never
    reaches the chipper on an older pass. On a chip lot it
    restates moisture and dry stock weight.
    """
    require_date("checked_on", checked_on)
    if lot_id is None and chip_lot_id is None:
        raise ValidationError("a contamination check needs a lot_id or a chip_lot_id")
    moisture_bp = moisture_bp_from_sample(sample_wet_g, sample_dry_g)
    contamination_bp = contamination_bp_from_sample(sample_wet_g, contaminant_g)
    with store.transaction():
        lot: dict[str, object] | None = None
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "checked_on": checked_on,
            "tester": tester,
            "sample_wet_g": sample_wet_g,
            "sample_dry_g": sample_dry_g,
            "contaminant_g": contaminant_g,
            "moisture_bp": moisture_bp,
            "contamination_bp": contamination_bp,
        }
        if lot_id is not None:
            lot = get_record(store, registry, "timber-lot", lot_id)
            check_facility(lot, facility_id, "lot")
            values["lot_id"] = lot_id
        chip_lot: dict[str, object] | None = None
        if chip_lot_id is not None:
            chip_lot = get_record(store, registry, "chip-lot", chip_lot_id)
            check_facility(chip_lot, facility_id, "chip lot")
            if str(chip_lot["status"]) == "closed":
                raise ConflictError(f"chip lot {chip_lot['code']} is closed")
            values["chip_lot_id"] = chip_lot_id
        check = create_record(store, registry, "contamination-check", values, actor=actor)
        lot_status = str(lot["status"]) if lot is not None else ""
        if lot is not None and lot_id is not None:
            lot = update_record(
                store,
                registry,
                "timber-lot",
                lot_id,
                {
                    "moisture_bp": moisture_bp,
                    "contamination_bp": contamination_bp,
                    "dry_g": dry_weight_g(row_int(lot, "net_g"), moisture_bp),
                },
                actor=actor,
            )
            source = get_record(store, registry, "timber-source", row_int(lot, "source_id"))
            over = moisture_bp > row_int(source, "moisture_limit_bp") or (
                contamination_bp > row_int(source, "contamination_limit_bp")
            )
            if lot_status == "accepted" and over:
                lot = transition_record(
                    store, registry, "timber-lot", lot_id, "rejected", actor=actor
                )
                lot_status = str(lot["status"])
        if chip_lot is not None and chip_lot_id is not None:
            chip_lot = update_record(
                store,
                registry,
                "chip-lot",
                chip_lot_id,
                {
                    "moisture_bp": moisture_bp,
                    "dry_g": dry_weight_g(row_int(chip_lot, "stock_g"), moisture_bp),
                },
                actor=actor,
            )
    return {
        "check": check,
        "moisture_bp": moisture_bp,
        "contamination_bp": contamination_bp,
        "lot_status": lot_status,
    }


def start_chip_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    chipped_on: str,
    operator: str,
    screen_mm: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Feed an accepted lot into the chipper.

    The whole lot is the batch: input weight and dry weight
    are taken from the lot record inside the transaction, so
    a contamination restatement can never leave the batch
    describing a different lot. The lot moves to chipped in
    the same transaction.
    """
    require_date("chipped_on", chipped_on)
    require_non_negative("screen_mm", screen_mm)
    with store.transaction():
        lot = get_record(store, registry, "timber-lot", lot_id)
        check_facility(lot, facility_id, "lot")
        if str(lot["status"]) != "accepted":
            raise ConflictError(f"lot {lot['code']} is {lot['status']}")
        batch = create_record(
            store,
            registry,
            "chip-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "chipped_on": chipped_on,
                "operator": operator,
                "input_g": row_int(lot, "net_g"),
                "input_dry_g": row_int(lot, "dry_g"),
                "screen_mm": screen_mm,
            },
            actor=actor,
        )
        lot = transition_record(store, registry, "timber-lot", lot_id, "chipped", actor=actor)
    return {"batch": batch, "lot": lot}


def void_chip_batch(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a chipping batch, returning its lot to accepted.

    Voiding is the correction path for a batch recorded in
    error before screening starts; a completed batch has
    already become chip and mulch, so it is final.
    """
    with store.transaction():
        batch = get_record(store, registry, "chip-batch", batch_id)
        if str(batch["status"]) != "chipping":
            raise ConflictError(f"batch {batch['code']} is {batch['status']}")
        lot_id = row_int(batch, "lot_id")
        lot = get_record(store, registry, "timber-lot", lot_id)
        if str(lot["status"]) != "chipped":
            raise ConflictError(f"lot {lot['code']} is {lot['status']}")
        lot = transition_record(store, registry, "timber-lot", lot_id, "accepted", actor=actor)
        voided = transition_record(store, registry, "chip-batch", batch_id, "void", actor=actor)
    return {"batch": voided, "lot": lot}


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
