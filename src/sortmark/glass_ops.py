"""Glass cullet operations: lots, sorting, checks, feed, shipments.

Every operation checks and writes in one transaction, with audit
rows from the record engine, so stock, status and price can
never drift apart. Pure rules live in :mod:`sortmark.glass`;
reports live in :mod:`sortmark.glass_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.glass import (
    batch_total_kg,
    bunker_headroom_kg,
    check_verdict,
    contamination_total_bp,
    dominant_colour,
    grade_accepts_colour,
    lot_purchase_cents,
    lot_verdict,
    purity_standing,
    require_bp,
    sorter_reject_bp,
    sorter_yield_bp,
    stock_after_kg,
    validate_colour_mix,
    validate_sort_balance,
    virgin_displaced_kg,
)
from sortmark.money import require_positive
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


def receive_cullet_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    received_on: str,
    net_kg: int,
    clear_bp: int,
    green_bp: int,
    amber_bp: int,
    other_bp: int,
    contamination_bp: int = 0,
    moisture_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound cullet lot and judge it at the gate.

    The colour mix must describe the whole lot and the source
    must be active at this facility. Contamination past the
    source limit rejects the lot in the same transaction that
    records it, so a rejected lot is evidence, not a rumour; a
    marginal lot is accepted but named as marginal.
    """
    require_date("received_on", received_on)
    require_positive("net_kg", net_kg)
    validate_colour_mix(clear_bp, green_bp, amber_bp, other_bp)
    require_bp("contamination_bp", contamination_bp)
    require_bp("moisture_bp", moisture_bp)
    with store.transaction():
        source = get_record(store, registry, "cullet-source", source_id)
        check_facility(source, facility_id, "source")
        if str(source["status"]) != "active":
            raise ConflictError(f"source {source['code']} is {source['status']}")
        verdict = lot_verdict(contamination_bp, row_int(source, "contamination_limit_bp"))
        lot = create_record(
            store,
            registry,
            "cullet-lot",
            {
                "code": code,
                "facility_id": facility_id,
                "source_id": source_id,
                "received_on": received_on,
                "net_kg": net_kg,
                "clear_bp": clear_bp,
                "green_bp": green_bp,
                "amber_bp": amber_bp,
                "other_bp": other_bp,
                "contamination_bp": contamination_bp,
                "moisture_bp": moisture_bp,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        lot = transition_record(
            store, registry, "cullet-lot", row_int(lot, "id"), outcome, actor=actor
        )
    return {
        "lot": lot,
        "verdict": verdict,
        "dominant_colour": dominant_colour(clear_bp, green_bp, amber_bp, other_bp),
        "purchase_cents": lot_purchase_cents(net_kg, row_int(source, "purchase_cents_per_tonne")),
    }


def record_cullet_check(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    checked_on: str,
    checker: str,
    grade: str,
    ceramic_bp: int,
    metal_bp: int,
    organic_bp: int,
    moisture_bp: int = 0,
    lot_id: int | None = None,
    bunker_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a contamination check against a furnace grade.

    A check must name a lot, a bunker, or both, at this facility.
    A failing check on an accepted lot rejects the lot in the
    same transaction: cullet that would stone a furnace never
    reaches the sorter on the strength of an older pass. The
    verdict is computed and returned, never stored, so grade
    limits can be restated without rewriting history.
    """
    require_date("checked_on", checked_on)
    if lot_id is None and bunker_id is None:
        raise ValidationError("a cullet check needs a lot_id or a bunker_id")
    verdict = check_verdict(grade, ceramic_bp, metal_bp, organic_bp, moisture_bp)
    with store.transaction():
        lot: dict[str, object] | None = None
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "checked_on": checked_on,
            "checker": checker,
            "grade": grade,
            "ceramic_bp": ceramic_bp,
            "metal_bp": metal_bp,
            "organic_bp": organic_bp,
            "moisture_bp": moisture_bp,
        }
        if lot_id is not None:
            lot = get_record(store, registry, "cullet-lot", lot_id)
            check_facility(lot, facility_id, "lot")
            values["lot_id"] = lot_id
        if bunker_id is not None:
            bunker = get_record(store, registry, "cullet-bunker", bunker_id)
            check_facility(bunker, facility_id, "bunker")
            if str(bunker["status"]) == "closed":
                raise ConflictError(f"bunker {bunker['code']} is closed")
            values["bunker_id"] = bunker_id
        check = create_record(store, registry, "cullet-check", values, actor=actor)
        lot_status = str(lot["status"]) if lot is not None else ""
        if verdict == "fail" and lot is not None and lot_status == "accepted":
            lot = transition_record(
                store, registry, "cullet-lot", row_int(lot, "id"), "rejected", actor=actor
            )
            lot_status = str(lot["status"])
    return {
        "check": check,
        "verdict": verdict,
        "total_bp": contamination_total_bp(ceramic_bp, metal_bp, organic_bp),
        "lot_status": lot_status,
    }


def feed_furnace_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bunker_id: int,
    fed_on: str,
    grade: str,
    net_kg: int,
    cullet_share_bp: int = 10000,
    actor: str = "cli",
) -> dict[str, object]:
    """Feed a bunker drawdown into a furnace batch.

    The grade must accept the bunker colour and the bunker must
    hold the weight: stock never goes negative, checked inside
    the transaction that draws it down. Virgin batch displaced
    is reported from the cullet share of the recipe.
    """
    require_date("fed_on", fed_on)
    require_positive("net_kg", net_kg)
    require_bp("cullet_share_bp", cullet_share_bp)
    batch_kg = batch_total_kg(net_kg, cullet_share_bp)
    with store.transaction():
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        check_facility(bunker, facility_id, "bunker")
        if str(bunker["status"]) != "open":
            raise ConflictError(f"bunker {bunker['code']} is {bunker['status']}")
        if not grade_accepts_colour(grade, str(bunker["colour"])):
            raise ConflictError(
                f"grade {grade} cannot draw {bunker['colour']} cullet from bunker {bunker['code']}"
            )
        stock = row_int(bunker, "stock_kg")
        if net_kg > stock:
            raise ConflictError(f"bunker {bunker['code']} holds {stock} kg, cannot feed {net_kg}")
        batch = create_record(
            store,
            registry,
            "furnace-feed-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "bunker_id": bunker_id,
                "fed_on": fed_on,
                "grade": grade,
                "net_kg": net_kg,
                "cullet_share_bp": cullet_share_bp,
            },
            actor=actor,
        )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(stock, 0, net_kg)},
            actor=actor,
        )
    return {
        "batch": batch,
        "bunker": bunker,
        "batch_total_kg": batch_kg,
        "virgin_displaced_kg": virgin_displaced_kg(net_kg, cullet_share_bp),
    }


def void_furnace_feed(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a feed batch, returning its weight to the bunker.

    Voiding is the correction path for a batch recorded in
    error; the returned weight must still fit the bunker, so a
    bunker refilled since the feed refuses the void rather than
    overflowing silently.
    """
    with store.transaction():
        batch = get_record(store, registry, "furnace-feed-batch", batch_id)
        if str(batch["status"]) != "fed":
            raise ConflictError(f"batch {batch['code']} is {batch['status']}")
        bunker_id = row_int(batch, "bunker_id")
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        headroom = bunker_headroom_kg(row_int(bunker, "capacity_kg"), row_int(bunker, "stock_kg"))
        net_kg = row_int(batch, "net_kg")
        if net_kg > headroom:
            raise ConflictError(
                f"bunker {bunker['code']} has {headroom} kg headroom, cannot take back {net_kg}"
            )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(row_int(bunker, "stock_kg"), net_kg, 0)},
            actor=actor,
        )
        voided = transition_record(
            store, registry, "furnace-feed-batch", batch_id, "void", actor=actor
        )
    return {"batch": voided, "bunker": bunker}
