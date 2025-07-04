"""RDF operations: gate, shred, bales, lots, tests, targets.

Checks and writes share one transaction so feedstock cannot
be processed before acceptance and a batch cannot yield
more than went in. Figures come from :mod:`sortmark.rdf`.
"""

from __future__ import annotations

from sortmark.domain_rdf import AGGREGATE_GRADINGS, AGGREGATE_TYPES, BALE_GRADES
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.rdf import (
    aggregate_grade,
    aggregate_price_cents_per_kg,
    aggregate_value_cents,
    bale_density_kg_per_m3,
    bale_factor_bp,
    bale_price_cents_per_kg,
    bale_value_cents,
    batch_loss_grams,
    calorific_band,
    dry_grams,
    expected_rdf_grams,
    feedstock_value_cents,
    feedstock_verdict,
    fines_disposal_at_rate_cents,
    fines_disposal_cents,
    fines_disposal_rate_cents_per_kg,
    grams_per_bale,
    rdf_yield_bp,
    shipment_net_cents,
    shipment_value_per_kg_cents,
    target_attainment_bp,
    target_bonus_cents,
    target_remaining_grams,
    target_verdict,
    test_fee_cents,
    test_verdict,
    yield_verdict,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice, require_date


def accept_rdf_feedstock(
    store: Store, registry: SpecRegistry, feedstock_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Gate a received feedstock load and value its expected RDF.

    The verdict comes from its chlorine, moisture and inert
    shares; expectation, total and status land together.
    """
    with store.transaction():
        feedstock = get_record(store, registry, "rdf-feedstock", feedstock_id)
        if str(feedstock["status"]) not in ("received", "quarantined"):
            raise ConflictError(f"rdf feedstock {feedstock['code']} is {feedstock['status']}")
        chlorine = row_int(feedstock, "chlorine_bp")
        moisture = row_int(feedstock, "moisture_bp")
        inert = row_int(feedstock, "inert_bp")
        verdict = feedstock_verdict(chlorine, moisture, inert)
        category = str(feedstock["category"])
        gross = row_int(feedstock, "gross_grams")
        expected = expected_rdf_grams(gross, category)
        total = feedstock_value_cents(gross, category)
        update_record(
            store,
            registry,
            "rdf-feedstock",
            feedstock_id,
            {"expected_rdf_grams": expected, "total_cents": total},
            actor=actor,
        )
        target = {"accept": "accepted", "quarantine": "quarantined", "reject": "rejected"}[
            verdict
        ]
        if target == str(feedstock["status"]):
            updated = get_record(store, registry, "rdf-feedstock", feedstock_id)
        else:
            updated = transition_record(
                store, registry, "rdf-feedstock", feedstock_id, target, actor=actor
            )
    return {
        "feedstock": updated,
        "verdict": verdict,
        "expected_rdf_grams": expected,
        "total_cents": total,
        "dry_grams": dry_grams(gross, moisture),
    }


def complete_rdf_batch(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    rdf_grams: int,
    aggregate_grams: int = 0,
    fines_grams: int = 0,
    reject_grams: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an RDF batch with its screened outputs.

    Outputs together may not exceed input; the rest is loss.
    An accepted feedstock is marked processed in the same write.
    """
    require_non_negative("rdf_grams", rdf_grams)
    require_non_negative("aggregate_grams", aggregate_grams)
    require_non_negative("fines_grams", fines_grams)
    require_non_negative("reject_grams", reject_grams)
    with store.transaction():
        batch = get_record(store, registry, "rdf-batch", batch_id)
        if str(batch["status"]) not in ("planned", "in_progress"):
            raise ConflictError(f"rdf batch {batch['code']} is {batch['status']}")
        input_grams = row_int(batch, "input_grams")
        require_positive("input_grams", input_grams)
        loss = batch_loss_grams(input_grams, rdf_grams, aggregate_grams, fines_grams, reject_grams)
        category = "mixed"
        feedstock_id = batch["rdf_feedstock_id"]
        if feedstock_id is not None:
            feedstock = get_record(store, registry, "rdf-feedstock", int(str(feedstock_id)))
            require_at_facility(feedstock, row_int(batch, "facility_id"), "rdf feedstock")
            if str(feedstock["status"]) not in ("accepted", "processed"):
                raise ConflictError(f"rdf feedstock {feedstock['code']} is {feedstock['status']}")
            if input_grams > row_int(feedstock, "gross_grams"):
                raise ValidationError("input_grams exceeds the feedstock gross_grams")
            category = str(feedstock["category"])
        update_record(
            store,
            registry,
            "rdf-batch",
            batch_id,
            {
                "rdf_grams": rdf_grams,
                "aggregate_grams": aggregate_grams,
                "fines_grams": fines_grams,
                "reject_grams": reject_grams,
            },
            actor=actor,
        )
        updated = transition_record(
            store, registry, "rdf-batch", batch_id, "completed", actor=actor
        )
        if feedstock_id is not None and str(feedstock["status"]) == "accepted":
            transition_record(
                store, registry, "rdf-feedstock", int(str(feedstock_id)), "processed", actor=actor
            )
    yield_bp = rdf_yield_bp(rdf_grams, input_grams)
    return {
        "batch": updated,
        "yield_bp": yield_bp,
        "yield_verdict": yield_verdict(yield_bp, category),
        "category": category,
        "loss_grams": loss,
    }


def _batch_at_facility(
    store: Store, registry: SpecRegistry, batch_id: int | None, facility_id: int
) -> None:
    """Refuse a lot booked against another facility's batch."""
    if batch_id is None:
        return
    batch = get_record(store, registry, "rdf-batch", batch_id)
    require_at_facility(batch, facility_id, "rdf batch")


def book_rdf_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    grade: str,
    grams: int,
    volume_litres: int = 0,
    calorific_kj_per_kg: int = 0,
    moisture_bp: int = 0,
    chlorine_bp: int = 0,
    price_cents_per_kg: int = 0,
    rdf_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book an RDF bale priced on heat, purity and density.

    With no agreed price the grade band price stands; the
    stored total carries calorific, chlorine, moisture and
    density adjustments exactly once.
    """
    require_choice("grade", grade, BALE_GRADES)
    require_positive("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    price = price_cents_per_kg or bale_price_cents_per_kg(grade)
    total = bale_value_cents(
        grams, price, calorific_kj_per_kg, chlorine_bp, moisture_bp, volume_litres
    )
    density = bale_density_kg_per_m3(grams, volume_litres) if volume_litres else 450
    with store.transaction():
        _batch_at_facility(store, registry, rdf_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "grade": grade,
            "grams": grams,
            "volume_litres": volume_litres,
            "calorific_kj_per_kg": calorific_kj_per_kg,
            "moisture_bp": moisture_bp,
            "chlorine_bp": chlorine_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if rdf_batch_id is not None:
            values["rdf_batch_id"] = rdf_batch_id
        bale = create_record(store, registry, "rdf-bale", values, actor=actor)
    return {
        "bale": bale,
        "price_cents_per_kg": price,
        "total_cents": total,
        "calorific_band": calorific_band(calorific_kj_per_kg),
        "density_kg_per_m3": density,
        "factor_bp": bale_factor_bp(calorific_kj_per_kg, chlorine_bp, moisture_bp, density),
    }


def book_aggregate_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    aggregate_type: str,
    grading: str,
    grams: int,
    fines_bp: int = 0,
    contamination_bp: int = 0,
    price_cents_per_kg: int = 0,
    rdf_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book an aggregate lot priced by type and grading.

    With no agreed price the type price stands; excess
    fines and contamination are deducted exactly once.
    """
    require_choice("aggregate_type", aggregate_type, AGGREGATE_TYPES)
    require_choice("grading", grading, AGGREGATE_GRADINGS)
    require_positive("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    price = price_cents_per_kg or aggregate_price_cents_per_kg(aggregate_type)
    total = aggregate_value_cents(grams, price, grading, fines_bp, contamination_bp)
    with store.transaction():
        _batch_at_facility(store, registry, rdf_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "aggregate_type": aggregate_type,
            "grading": grading,
            "grams": grams,
            "fines_bp": fines_bp,
            "contamination_bp": contamination_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if rdf_batch_id is not None:
            values["rdf_batch_id"] = rdf_batch_id
        lot = create_record(store, registry, "aggregate-lot", values, actor=actor)
    return {
        "lot": lot,
        "price_cents_per_kg": price,
        "total_cents": total,
        "quality_grade": aggregate_grade(fines_bp, contamination_bp),
    }


def manifest_fines_lot(
    store: Store, registry: SpecRegistry, lot_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Manifest a fines lot at its organic-band disposal rate.

    With no agreed rate the organic band rate stands, wet
    fines paying the leachate surcharge; the stored total
    and manifested status land together.
    """
    with store.transaction():
        lot = get_record(store, registry, "fines-lot", lot_id)
        if str(lot["status"]) not in ("stored", "quarantined"):
            raise ConflictError(f"fines lot {lot['code']} is {lot['status']}")
        grams = row_int(lot, "grams")
        require_positive("grams", grams)
        organic = row_int(lot, "organic_bp")
        moisture = row_int(lot, "moisture_bp")
        rate = row_int(lot, "disposal_cents_per_kg")
        if rate == 0:
            rate = fines_disposal_rate_cents_per_kg(organic)
            total = fines_disposal_cents(grams, organic, moisture)
        else:
            total = fines_disposal_at_rate_cents(grams, rate)
        update_record(
            store,
            registry,
            "fines-lot",
            lot_id,
            {"disposal_cents_per_kg": rate, "total_cents": total},
            actor=actor,
        )
        updated = transition_record(store, registry, "fines-lot", lot_id, "manifested", actor=actor)
    return {"lot": updated, "disposal_cents_per_kg": rate, "total_cents": total}


def issue_calorific_test(
    store: Store, registry: SpecRegistry, test_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Issue a draft calorific test and reprice its bale.

    The bale must sit at the same facility; the test's heat,
    moisture and chlorine overwrite the bale's estimates and
    its total is repriced at its stored base price, all in
    the transaction that issues the certificate.
    """
    with store.transaction():
        test = get_record(store, registry, "calorific-test", test_id)
        if str(test["status"]) != "draft":
            raise ConflictError(f"calorific test {test['code']} is {test['status']}")
        bale = get_record(store, registry, "rdf-bale", row_int(test, "rdf_bale_id"))
        require_at_facility(bale, row_int(test, "facility_id"), "rdf bale")
        if str(bale["status"]) not in ("stored", "reserved"):
            raise ConflictError(f"rdf bale {bale['code']} is {bale['status']}")
        calorific = row_int(test, "calorific_kj_per_kg")
        require_positive("calorific_kj_per_kg", calorific)
        moisture = row_int(test, "moisture_bp")
        chlorine = row_int(test, "chlorine_bp")
        ash = row_int(test, "ash_bp")
        fee = row_int(test, "fee_cents")
        if fee == 0:
            fee = test_fee_cents(str(test["method"]))
        bale_total = bale_value_cents(
            row_int(bale, "grams"),
            row_int(bale, "price_cents_per_kg"),
            calorific,
            chlorine,
            moisture,
            row_int(bale, "volume_litres"),
        )
        update_record(
            store,
            registry,
            "rdf-bale",
            row_int(bale, "id"),
            {
                "calorific_kj_per_kg": calorific,
                "moisture_bp": moisture,
                "chlorine_bp": chlorine,
                "total_cents": bale_total,
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "calorific-test",
            test_id,
            {"fee_cents": fee, "total_cents": fee},
            actor=actor,
        )
        updated = transition_record(
            store, registry, "calorific-test", test_id, "issued", actor=actor
        )
    return {
        "test": updated,
        "verdict": test_verdict(calorific, chlorine, moisture, ash),
        "calorific_band": calorific_band(calorific),
        "fee_cents": fee,
        "bale_total_cents": bale_total,
    }


def dispatch_rdf_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    shipped_on: str | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned RDF shipment at its net value.

    Freight and handling are deducted from gross value in
    the same transaction; a shipment that would net zero
    or less is refused and stays planned.
    """
    if shipped_on is not None:
        require_date("shipped_on", shipped_on)
    with store.transaction():
        shipment = get_record(store, registry, "rdf-shipment", shipment_id)
        if str(shipment["status"]) != "planned":
            raise ConflictError(f"rdf shipment {shipment['code']} is {shipment['status']}")
        grams = row_int(shipment, "grams")
        require_positive("grams", grams)
        value = row_int(shipment, "value_cents")
        require_positive("value_cents", value)
        net = shipment_net_cents(
            value, row_int(shipment, "freight_cents"), row_int(shipment, "handling_bp")
        )
        if net <= 0:
            raise ValidationError("shipment freight and handling exceed its value")
        values: dict[str, object] = {"total_cents": net}
        if shipped_on is not None:
            values["shipped_on"] = shipped_on
        update_record(store, registry, "rdf-shipment", shipment_id, values, actor=actor)
        updated = transition_record(
            store, registry, "rdf-shipment", shipment_id, "dispatched", actor=actor
        )
    bales = row_int(shipment, "bales")
    return {
        "shipment": updated,
        "net_cents": net,
        "value_cents_per_kg": shipment_value_per_kg_cents(value, grams),
        "grams_per_bale": grams_per_bale(grams, bales) if bales else 0,
    }


def assess_rdf_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    achieved_grams: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Assess an active target against grams actually produced.

    Attainment is stored unclamped so over-achievement is
    visible; the bonus pays only on grams beyond target.
    The target moves to met or missed in the same write.
    """
    require_non_negative("achieved_grams", achieved_grams)
    with store.transaction():
        target = get_record(store, registry, "rdf-target", target_id)
        if str(target["status"]) not in ("draft", "active"):
            raise ConflictError(f"rdf target {target['code']} is {target['status']}")
        target_grams = row_int(target, "target_grams")
        require_positive("target_grams", target_grams)
        if str(target["ends_on"]) < str(target["starts_on"]):
            raise ValidationError("ends_on is before starts_on")
        attainment = target_attainment_bp(achieved_grams, target_grams)
        bonus = target_bonus_cents(
            achieved_grams, target_grams, row_int(target, "bonus_cents_per_kg")
        )
        if str(target["status"]) == "draft":
            transition_record(store, registry, "rdf-target", target_id, "active", actor=actor)
        update_record(
            store,
            registry,
            "rdf-target",
            target_id,
            {
                "achieved_grams": achieved_grams,
                "attainment_bp": attainment,
                "total_cents": bonus,
            },
            actor=actor,
        )
        verdict = target_verdict(attainment)
        updated = transition_record(
            store,
            registry,
            "rdf-target",
            target_id,
            "met" if verdict == "met" else "missed",
            actor=actor,
        )
    return {
        "target": updated,
        "attainment_bp": attainment,
        "verdict": verdict,
        "remaining_grams": target_remaining_grams(achieved_grams, target_grams),
        "bonus_cents": bonus,
    }
