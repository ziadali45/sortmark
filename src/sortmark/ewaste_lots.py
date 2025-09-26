"""E-waste cable lots and hazardous component manifests.

Split from :mod:`sortmark.ewaste_ops`, which re-exports
these names. Checks and writes share one transaction;
exact figures come from :mod:`sortmark.ewaste`.
"""

from __future__ import annotations

from sortmark.domain_ewaste import CABLE_TYPES
from sortmark.errors import ConflictError
from sortmark.ewaste import (
    cable_price_cents_per_kg,
    cable_value_cents,
    hazardous_disposal_cents,
    hazardous_rate_cents_per_kg,
)
from sortmark.money import div_half_up, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice


def batch_at_facility(
    store: Store, registry: SpecRegistry, batch_id: int | None, facility_id: int
) -> None:
    """Refuse a lot booked against another facility's batch."""
    if batch_id is None:
        return
    batch = get_record(store, registry, "dismantle-batch", batch_id)
    require_at_facility(batch, facility_id, "dismantle batch")


def book_cable_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    cable_type: str,
    grams: int,
    copper_bp: int = 0,
    insulation_bp: int = 0,
    dismantle_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a cable lot valued on its metal content.

    The stored per-kilogram rate is the effective rate from
    the same content rule, so rate and total always agree.
    """
    require_choice("cable_type", cable_type, CABLE_TYPES)
    require_positive("grams", grams)
    total = cable_value_cents(grams, cable_type, copper_bp, insulation_bp)
    price = cable_price_cents_per_kg(cable_type, copper_bp, insulation_bp)
    with store.transaction():
        batch_at_facility(store, registry, dismantle_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "cable_type": cable_type,
            "grams": grams,
            "copper_bp": copper_bp,
            "insulation_bp": insulation_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if dismantle_batch_id is not None:
            values["dismantle_batch_id"] = dismantle_batch_id
        lot = create_record(store, registry, "cable-lot", values, actor=actor)
    return {"lot": lot, "price_cents_per_kg": price, "total_cents": total}


def manifest_hazardous_component(
    store: Store, registry: SpecRegistry, component_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Manifest a hazardous component at its disposal rate.

    With no agreed rate the kind's indicative rate stands;
    the stored total and the manifested status land together.
    """
    with store.transaction():
        component = get_record(store, registry, "hazardous-component", component_id)
        if str(component["status"]) not in ("stored", "quarantined"):
            raise ConflictError(f"hazardous component {component['code']} is {component['status']}")
        kind = str(component["kind"])
        grams = row_int(component, "grams")
        require_positive("grams", grams)
        rate = row_int(component, "disposal_cents_per_kg")
        if rate == 0:
            rate = hazardous_rate_cents_per_kg(kind)
            total = hazardous_disposal_cents(grams, kind)
        else:
            total = div_half_up(grams * rate, 1000)
        update_record(
            store,
            registry,
            "hazardous-component",
            component_id,
            {"disposal_cents_per_kg": rate, "total_cents": total},
            actor=actor,
        )
        updated = transition_record(
            store, registry, "hazardous-component", component_id, "manifested", actor=actor
        )
    return {
        "component": updated,
        "disposal_cents_per_kg": rate,
        "total_cents": total,
    }
