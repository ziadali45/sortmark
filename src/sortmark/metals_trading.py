"""Scrap metals trading: grades, shearing, bales and targets.

Grade activation, shear completion, bale booking and target
closing each check and write in one transaction, reusing the
exact rules in :mod:`sortmark.metals` so a stored total always
matches the figure the operation reported.
"""

from __future__ import annotations

from sortmark.domain_metals import METAL_TYPES
from sortmark.errors import ConflictError, ValidationError
from sortmark.metals import (
    BASE_PRICE_CENTS_PER_KG,
    bale_density_kg_per_m3,
    bale_density_verdict,
    grade_price_cents_per_kg,
    separation_loss_kg,
    shear_scrap_bp,
    shear_yield_bp,
    target_attainment_bp,
    target_shortfall_kg,
    target_verdict,
)
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice, require_date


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


def bale_metal(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    metal_type: str,
    baled_on: str,
    kg: int,
    length_mm: int,
    width_mm: int,
    height_mm: int,
    price_cents_per_kg: int = 0,
    metal_lot_id: int | None = None,
    metal_grade_id: int | None = None,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a metal bale with density and total priced at booking.

    A bale under the density floor is refused: it would waste
    freight and no buyer takes it. The price falls back to the
    grade rate, then the base metal price, when none is given.
    """
    require_choice("metal_type", metal_type, METAL_TYPES)
    require_date("baled_on", baled_on)
    require_positive("kg", kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    density = bale_density_kg_per_m3(kg, length_mm, width_mm, height_mm)
    verdict = bale_density_verdict(density)
    if verdict == "reject":
        raise ValidationError(f"bale density {density} kg/m3 is below the shipping floor")
    with store.transaction():
        price = price_cents_per_kg
        if price == 0 and metal_grade_id is not None:
            grade = get_record(store, registry, "metal-grade", metal_grade_id)
            if str(grade["status"]) != "active":
                raise ConflictError(f"metal grade {grade['code']} is {grade['status']}")
            price = row_int(grade, "price_cents_per_kg")
        if price == 0:
            price = BASE_PRICE_CENTS_PER_KG[metal_type]
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "metal_type": metal_type,
            "baled_on": baled_on,
            "kg": kg,
            "length_mm": length_mm,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "density_kg_per_m3": density,
            "price_cents_per_kg": price,
            "total_cents": kg * price,
        }
        if metal_lot_id is not None:
            values["metal_lot_id"] = metal_lot_id
        if metal_grade_id is not None:
            values["metal_grade_id"] = metal_grade_id
        if party_id is not None:
            values["party_id"] = party_id
        bale = create_record(store, registry, "metal-bale", values, actor=actor)
    return {"bale": bale, "density_kg_per_m3": density, "density_verdict": verdict}


def advance_metal_bale(
    store: Store,
    registry: SpecRegistry,
    bale_id: int,
    *,
    to_status: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Reserve or ship a stored bale along its lifecycle."""
    if to_status not in ("reserved", "shipped", "stored"):
        raise ValidationError("to_status must be reserved, shipped or stored")
    with store.transaction():
        bale = get_record(store, registry, "metal-bale", bale_id)
        updated = transition_record(store, registry, "metal-bale", bale_id, to_status, actor=actor)
    return {"bale": updated, "from_status": str(bale["status"]), "to_status": to_status}


def close_metal_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    actual_kg: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Close an open target met or missed on its actual weight."""
    if actual_kg is not None:
        require_non_negative("actual_kg", actual_kg)
    with store.transaction():
        target = get_record(store, registry, "metal-target", target_id)
        if str(target["status"]) != "open":
            raise ConflictError(f"metal target {target['code']} is {target['status']}")
        actual = row_int(target, "actual_kg") if actual_kg is None else actual_kg
        target_kg = row_int(target, "target_kg")
        verdict = target_verdict(actual, target_kg)
        if actual_kg is not None:
            update_record(
                store, registry, "metal-target", target_id, {"actual_kg": actual}, actor=actor
            )
        updated = transition_record(
            store, registry, "metal-target", target_id, verdict, actor=actor
        )
    return {
        "target": updated,
        "verdict": verdict,
        "attainment_bp": target_attainment_bp(actual, target_kg),
        "shortfall_kg": target_shortfall_kg(actual, target_kg),
    }
