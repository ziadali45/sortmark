"""Paper operations: bales, moisture tests, pulping, repulping.

Every operation checks and writes in one transaction, with
audit rows from the record engine, so stock, status and price
can never drift apart. Pure rules live in
:mod:`sortmark.paper`; reports live in
:mod:`sortmark.paper_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.paper import (
    bale_grade_band,
    bale_purchase_cents,
    bale_verdict,
    dry_weight_g,
    fibre_yield_bp,
    moisture_bp_from_sample,
    net_weight_g,
    pulper_consistency_bp,
    reject_disposal_cents,
    repulp_loss_bp,
    require_bp,
    validate_repulp_balance,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def check_facility(row: dict[str, object], facility_id: int, kind: str) -> None:
    require_at_facility(row, facility_id, kind)


def receive_paper_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    grade_id: int,
    supplier: str,
    received_on: str,
    gross_g: int,
    tare_g: int = 0,
    moisture_bp: int = 0,
    prohibitives_bp: int = 0,
    outthrow_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound bale and judge it against its grade.

    Net and dry weights are derived exactly from gross, tare
    and moisture, and the grade must be active at this
    facility. A bale past any grade limit is rejected in the
    same transaction that records it, so a rejected bale is
    evidence, not a rumour; a marginal bale is accepted but
    named as marginal, with its purchase value corrected to
    the grade target moisture.
    """
    require_date("received_on", received_on)
    net_g = net_weight_g(gross_g, tare_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("prohibitives_bp", prohibitives_bp)
    require_bp("outthrow_bp", outthrow_bp)
    with store.transaction():
        grade = get_record(store, registry, "paper-grade", grade_id)
        check_facility(grade, facility_id, "grade")
        if str(grade["status"]) != "active":
            raise ConflictError(f"grade {grade['code']} is {grade['status']}")
        verdict = bale_verdict(
            moisture_bp,
            prohibitives_bp,
            outthrow_bp,
            row_int(grade, "moisture_limit_bp"),
            row_int(grade, "prohibitives_limit_bp"),
            row_int(grade, "outthrow_limit_bp"),
        )
        bale = create_record(
            store,
            registry,
            "paper-bale",
            {
                "code": code,
                "facility_id": facility_id,
                "grade_id": grade_id,
                "supplier": supplier,
                "received_on": received_on,
                "gross_g": gross_g,
                "tare_g": tare_g,
                "net_g": net_g,
                "dry_g": dry_weight_g(net_g, moisture_bp),
                "moisture_bp": moisture_bp,
                "prohibitives_bp": prohibitives_bp,
                "outthrow_bp": outthrow_bp,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        bale = transition_record(
            store, registry, "paper-bale", row_int(bale, "id"), outcome, actor=actor
        )
    return {
        "bale": bale,
        "verdict": verdict,
        "grade_band": bale_grade_band(prohibitives_bp, outthrow_bp),
        "purchase_cents": bale_purchase_cents(
            net_g,
            moisture_bp,
            row_int(grade, "target_moisture_bp"),
            row_int(grade, "base_price_cents_per_tonne"),
        ),
    }


def record_moisture_test(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    tested_on: str,
    tester: str,
    sample_wet_g: int,
    sample_dry_g: int,
    bale_id: int | None = None,
    fibre_lot_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record an oven moisture test against a bale or fibre lot.

    A test must name a bale, a fibre lot, or both, at this
    facility. The measured moisture is computed from the sample
    weights, never typed in. On a bale it restates the bale
    moisture and dry weight in the same transaction, and a
    result past the grade limit rejects an accepted bale: fibre
    bought as dry never reaches the pulper on an older pass.
    On a fibre lot it restates moisture and dry stock weight.
    """
    require_date("tested_on", tested_on)
    if bale_id is None and fibre_lot_id is None:
        raise ValidationError("a moisture test needs a bale_id or a fibre_lot_id")
    moisture_bp = moisture_bp_from_sample(sample_wet_g, sample_dry_g)
    with store.transaction():
        bale: dict[str, object] | None = None
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "tested_on": tested_on,
            "tester": tester,
            "sample_wet_g": sample_wet_g,
            "sample_dry_g": sample_dry_g,
            "moisture_bp": moisture_bp,
        }
        if bale_id is not None:
            bale = get_record(store, registry, "paper-bale", bale_id)
            check_facility(bale, facility_id, "bale")
            values["bale_id"] = bale_id
        lot: dict[str, object] | None = None
        if fibre_lot_id is not None:
            lot = get_record(store, registry, "fibre-lot", fibre_lot_id)
            check_facility(lot, facility_id, "fibre lot")
            if str(lot["status"]) == "closed":
                raise ConflictError(f"fibre lot {lot['code']} is closed")
            values["fibre_lot_id"] = fibre_lot_id
        test = create_record(store, registry, "moisture-test", values, actor=actor)
        bale_status = str(bale["status"]) if bale is not None else ""
        if bale is not None and bale_id is not None:
            bale = update_record(
                store,
                registry,
                "paper-bale",
                bale_id,
                {
                    "moisture_bp": moisture_bp,
                    "dry_g": dry_weight_g(row_int(bale, "net_g"), moisture_bp),
                },
                actor=actor,
            )
            grade = get_record(store, registry, "paper-grade", row_int(bale, "grade_id"))
            if bale_status == "accepted" and moisture_bp > row_int(grade, "moisture_limit_bp"):
                bale = transition_record(
                    store, registry, "paper-bale", bale_id, "rejected", actor=actor
                )
                bale_status = str(bale["status"])
        if lot is not None and fibre_lot_id is not None:
            lot = update_record(
                store,
                registry,
                "fibre-lot",
                fibre_lot_id,
                {
                    "moisture_bp": moisture_bp,
                    "dry_g": dry_weight_g(row_int(lot, "stock_g"), moisture_bp),
                },
                actor=actor,
            )
    return {"test": test, "moisture_bp": moisture_bp, "bale_status": bale_status}


def charge_pulper_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bale_id: int,
    charged_on: str,
    operator: str,
    water_litres: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Charge an accepted bale into the pulper.

    The whole bale is the charge: input weight and dry weight
    are taken from the bale record inside the transaction, so
    a moisture restatement can never leave the batch describing
    a different bale. The bale moves to pulped in the same
    transaction, and slurry consistency is reported from the
    dry fibre and process water.
    """
    require_date("charged_on", charged_on)
    require_non_negative("water_litres", water_litres)
    with store.transaction():
        bale = get_record(store, registry, "paper-bale", bale_id)
        check_facility(bale, facility_id, "bale")
        if str(bale["status"]) != "accepted":
            raise ConflictError(f"bale {bale['code']} is {bale['status']}")
        input_g = row_int(bale, "net_g")
        input_dry_g = row_int(bale, "dry_g")
        batch = create_record(
            store,
            registry,
            "pulper-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "bale_id": bale_id,
                "charged_on": charged_on,
                "operator": operator,
                "input_g": input_g,
                "input_dry_g": input_dry_g,
                "water_litres": water_litres,
            },
            actor=actor,
        )
        bale = transition_record(store, registry, "paper-bale", bale_id, "pulped", actor=actor)
    return {
        "batch": batch,
        "bale": bale,
        "consistency_bp": pulper_consistency_bp(input_dry_g, water_litres),
    }


def void_pulper_batch(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a charged batch, returning its bale to accepted.

    Voiding is the correction path for a charge recorded in
    error before repulping starts; a completed batch has
    already become fibre and rejects, so it is final.
    """
    with store.transaction():
        batch = get_record(store, registry, "pulper-batch", batch_id)
        if str(batch["status"]) != "charged":
            raise ConflictError(f"batch {batch['code']} is {batch['status']}")
        bale_id = row_int(batch, "bale_id")
        bale = get_record(store, registry, "paper-bale", bale_id)
        if str(bale["status"]) != "pulped":
            raise ConflictError(f"bale {bale['code']} is {bale['status']}")
        bale = transition_record(store, registry, "paper-bale", bale_id, "accepted", actor=actor)
        voided = transition_record(store, registry, "pulper-batch", batch_id, "void", actor=actor)
    return {"batch": voided, "bale": bale}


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
