"""Digestate, biogas and compost dispatch operations.

Checks and writes share one transaction so a tank cannot be
filled past capacity, a reading cannot name another
facility's tank, and a dispatch cannot draw compost the
windrow does not hold. Pure rules live in
:mod:`sortmark.organics_rules`; feedstock and windrow
operations live in :mod:`sortmark.organics`; reports live
in :mod:`sortmark.organics_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.organics_rules import (
    biogas_energy_kwh,
    biogas_verdict,
    digestate_fill_bp,
    digestate_solids_kg,
    digestate_standing,
    dispatch_total_cents,
    flare_required,
    methane_m3,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def fill_digestate(
    store: Store, registry: SpecRegistry, tank_id: int, *, litres: int, actor: str = "cli"
) -> dict[str, object]:
    """Add digestate to an in-service tank, refusing past capacity."""
    require_positive("litres", litres)
    with store.transaction():
        tank = get_record(store, registry, "digestate-tank", tank_id)
        if str(tank["status"]) != "in_service":
            raise ConflictError(f"digestate tank {tank['code']} is {tank['status']}")
        capacity = row_int(tank, "capacity_litres")
        current = row_int(tank, "current_litres")
        if current + litres > capacity:
            raise ConflictError(
                f"digestate tank {tank['code']} holds {current} of {capacity} litres, "
                f"cannot add {litres}"
            )
        updated = update_record(
            store,
            registry,
            "digestate-tank",
            tank_id,
            {"current_litres": current + litres},
            actor=actor,
        )
    return {
        "tank": updated,
        "fill_bp": digestate_fill_bp(capacity, current + litres),
        "standing": digestate_standing(capacity, current + litres),
    }


def empty_digestate(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    *,
    emptied_on: str,
    litres: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Draw digestate down for land spreading, restamping the tank.

    Omitting litres empties the tank whole. The solids drawn
    are reported so spreading records carry dry matter, not
    just tanker volume.
    """
    require_date("emptied_on", emptied_on)
    with store.transaction():
        tank = get_record(store, registry, "digestate-tank", tank_id)
        if str(tank["status"]) not in ("in_service", "cleaning"):
            raise ConflictError(f"digestate tank {tank['code']} is {tank['status']}")
        if emptied_on < str(tank["emptied_on"]):
            raise ValidationError("emptied_on must not be before the last emptying")
        current = row_int(tank, "current_litres")
        drawn = current if litres is None else litres
        require_non_negative("litres", drawn)
        if drawn > current:
            raise ConflictError(
                f"digestate tank {tank['code']} holds {current} litres, cannot draw {drawn}"
            )
        updated = update_record(
            store,
            registry,
            "digestate-tank",
            tank_id,
            {"current_litres": current - drawn, "emptied_on": emptied_on},
            actor=actor,
        )
    return {
        "tank": updated,
        "drawn_litres": drawn,
        "solids_kg": digestate_solids_kg(drawn, row_int(tank, "solids_bp")),
    }


def record_biogas_reading(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    read_on: str,
    reader: str,
    methane_bp: int,
    co2_bp: int,
    flow_m3: int,
    pressure_mbar: int = 0,
    digestate_tank_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a biogas reading with its energy and flare standing."""
    require_date("read_on", read_on)
    verdict = biogas_verdict(methane_bp, co2_bp)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "read_on": read_on,
            "reader": reader,
            "methane_bp": methane_bp,
            "co2_bp": co2_bp,
            "flow_m3": flow_m3,
            "pressure_mbar": pressure_mbar,
        }
        if digestate_tank_id is not None:
            tank = get_record(store, registry, "digestate-tank", digestate_tank_id)
            if row_int(tank, "facility_id") != facility_id:
                raise ConflictError(f"digestate tank {tank['code']} is at another facility")
            values["digestate_tank_id"] = digestate_tank_id
        reading = create_record(store, registry, "biogas-reading", values, actor=actor)
    return {
        "reading": reading,
        "verdict": verdict,
        "methane_m3": methane_m3(flow_m3, methane_bp),
        "energy_kwh": biogas_energy_kwh(flow_m3, methane_bp),
        "flare_required": flare_required(methane_bp, pressure_mbar),
    }


def book_dispatch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    party_id: int,
    dispatched_on: str,
    kg: int,
    grade: str,
    price_cents_per_tonne: int,
    windrow_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a compost dispatch, drawing its windrow down.

    The total is priced from weight, per-tonne rate and grade
    band at booking, so the invoice figure is fixed before the
    lorry is loaded. A windrow that does not hold the weight,
    or is not yet screened, refuses the whole booking.
    """
    require_date("dispatched_on", dispatched_on)
    require_positive("kg", kg)
    total = dispatch_total_cents(kg, price_cents_per_tonne, grade)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "party_id": party_id,
            "dispatched_on": dispatched_on,
            "kg": kg,
            "grade": grade,
            "price_cents_per_tonne": price_cents_per_tonne,
            "total_cents": total,
        }
        windrow: dict[str, object] | None = None
        if windrow_id is not None:
            windrow = get_record(store, registry, "windrow", windrow_id)
            if str(windrow["status"]) != "screened":
                raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
            if row_int(windrow, "facility_id") != facility_id:
                raise ConflictError(f"windrow {windrow['code']} is at another facility")
            current_kg = row_int(windrow, "current_kg")
            if kg > current_kg:
                raise ConflictError(
                    f"windrow {windrow['code']} holds {current_kg} kg, cannot dispatch {kg}"
                )
            windrow = update_record(
                store,
                registry,
                "windrow",
                windrow_id,
                {"current_kg": current_kg - kg},
                actor=actor,
            )
            values["windrow_id"] = windrow_id
        dispatch = create_record(store, registry, "compost-dispatch", values, actor=actor)
    return {"dispatch": dispatch, "windrow": windrow, "total_cents": total}


def advance_dispatch(
    store: Store,
    registry: SpecRegistry,
    dispatch_id: int,
    *,
    to_status: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Load, dispatch or deliver a booked compost dispatch.

    Cancelling is its own operation because it restores the
    windrow weight; every other step is a plain transition.
    """
    if to_status not in ("loaded", "dispatched", "delivered"):
        raise ValidationError(f"cannot advance a dispatch to {to_status}")
    with store.transaction():
        updated = transition_record(
            store, registry, "compost-dispatch", dispatch_id, to_status, actor=actor
        )
    return {"dispatch": updated, "total_cents": row_int(updated, "total_cents")}


def cancel_dispatch(
    store: Store, registry: SpecRegistry, dispatch_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Cancel a planned or loaded dispatch, restoring its windrow.

    The weight booked against the windrow returns in the same
    transaction, so cancelled compost is sellable again at
    once and never double-counted.
    """
    with store.transaction():
        dispatch = get_record(store, registry, "compost-dispatch", dispatch_id)
        if str(dispatch["status"]) not in ("planned", "loaded"):
            raise ConflictError(f"dispatch {dispatch['code']} is {dispatch['status']}")
        windrow: dict[str, object] | None = None
        windrow_id = dispatch.get("windrow_id")
        if isinstance(windrow_id, int):
            row = get_record(store, registry, "windrow", windrow_id)
            windrow = update_record(
                store,
                registry,
                "windrow",
                windrow_id,
                {"current_kg": row_int(row, "current_kg") + row_int(dispatch, "kg")},
                actor=actor,
            )
        cancelled = transition_record(
            store, registry, "compost-dispatch", dispatch_id, "cancelled", actor=actor
        )
    return {"dispatch": cancelled, "windrow": windrow}
