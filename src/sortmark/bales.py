"""Bale grading and shipment pricing.

Grades are contamination bands relative to the material target:
A at or below target, B at or below twice target, C at or below the
reject threshold, otherwise reject. Shipment value is integer cents:
kilograms times cents-per-tonne, divided by 1000, rounded half up.
"""

from __future__ import annotations

from sortmark.money import kg_value_cents
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def grade_for(contamination_bp: int, target_bp: int, reject_bp: int) -> str:
    if contamination_bp <= target_bp:
        return "a"
    if contamination_bp <= 2 * target_bp:
        return "b"
    if contamination_bp <= reject_bp:
        return "c"
    return "reject"


def grade_bale(
    store: Store, registry: SpecRegistry, bale_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    bale = get_record(store, registry, "bale", bale_id)
    material = get_record(store, registry, "material", row_int(bale, "material_id"))
    grade = grade_for(
        row_int(bale, "contamination_bp"),
        row_int(material, "target_contamination_bp"),
        row_int(material, "reject_contamination_bp"),
    )
    with store.transaction():
        updated = update_record(store, registry, "bale", bale_id, {"grade": grade}, actor=actor)
        if grade == "reject" and updated["status"] == "stored":
            updated = transition_record(store, registry, "bale", bale_id, "rejected", actor=actor)
    return updated


def shipment_value_cents(total_kg: int, price_cents_per_tonne: int) -> int:
    """Exact integer-cent value, rounding half a cent up."""
    return kg_value_cents(total_kg, price_cents_per_tonne)


def price_shipment(
    store: Store, registry: SpecRegistry, shipment_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    shipment = get_record(store, registry, "shipment", shipment_id)
    total = shipment_value_cents(
        row_int(shipment, "total_kg"),
        row_int(shipment, "price_cents_per_tonne"),
    )
    return update_record(
        store, registry, "shipment", shipment_id, {"total_cents": total}, actor=actor
    )
