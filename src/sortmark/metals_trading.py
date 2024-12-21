"""Scrap metals trading: grades, shearing, bales and targets.

Grade activation, shear completion, bale booking and target
closing each check and write in one transaction, reusing the
exact rules in :mod:`sortmark.metals` so a stored total always
matches the figure the operation reported.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.metals import (
    grade_price_cents_per_kg,
    separation_loss_kg,
    shear_scrap_bp,
    shear_yield_bp,
)
from sortmark.money import require_non_negative, require_positive
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def activate_metal_grade(
    store: Store, registry: SpecRegistry, grade_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft grade, pricing it from its band if unset.

    A grade with no agreed price takes the indicative
    base-times-band price for its metal type, so an active
    grade always carries a usable cents-per-kilogram rate.
    """
    with store.transaction():
        grade = get_record(store, registry, "metal-grade", grade_id)
        if str(grade["status"]) != "draft":
            raise ConflictError(f"metal grade {grade['code']} is {grade['status']}")
        price = row_int(grade, "price_cents_per_kg")
        if price == 0:
            price = grade_price_cents_per_kg(str(grade["metal_type"]), str(grade["grade"]))
            update_record(
                store,
                registry,
                "metal-grade",
                grade_id,
                {"price_cents_per_kg": price},
                actor=actor,
            )
        updated = transition_record(store, registry, "metal-grade", grade_id, "active", actor=actor)
    return {"grade": updated, "price_cents_per_kg": price}


def complete_shear_order(
    store: Store,
    registry: SpecRegistry,
    order_id: int,
    *,
    output_kg: int,
    scrap_kg: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a shear order with its yield and scrap shares.

    Output plus offcut scrap cannot exceed the order input;
    the unaccounted rest is reported as loss rather than
    silently absorbed into either figure.
    """
    require_non_negative("output_kg", output_kg)
    require_non_negative("scrap_kg", scrap_kg)
    with store.transaction():
        order = get_record(store, registry, "shear-order", order_id)
        if str(order["status"]) not in ("planned", "in_progress"):
            raise ConflictError(f"shear order {order['code']} is {order['status']}")
        input_kg = row_int(order, "input_kg")
        require_positive("input_kg", input_kg)
        loss = separation_loss_kg(input_kg, output_kg, scrap_kg)
        update_record(
            store,
            registry,
            "shear-order",
            order_id,
            {"output_kg": output_kg, "scrap_kg": scrap_kg},
            actor=actor,
        )
        updated = transition_record(
            store, registry, "shear-order", order_id, "completed", actor=actor
        )
    return {
        "order": updated,
        "yield_bp": shear_yield_bp(output_kg, input_kg),
        "scrap_bp": shear_scrap_bp(scrap_kg, input_kg),
        "loss_kg": loss,
    }
