"""RDF shipment dispatch and target assessment.

Split from :mod:`sortmark.rdf_ops`, which re-exports these
names. Checks and writes share one transaction; figures come
from :mod:`sortmark.rdf`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.rdf import (
    grams_per_bale,
    shipment_net_cents,
    shipment_value_per_kg_cents,
    target_attainment_bp,
    target_bonus_cents,
    target_remaining_grams,
    target_verdict,
)
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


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
