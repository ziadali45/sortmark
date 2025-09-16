"""Residual operations: loads, credits, samples, targets.

Split from :mod:`sortmark.residual`, which keeps cell capping
and re-exports these operations, so existing importers are
unchanged. Checks and writes share one transaction, as in the
capping path, so a load cannot be priced against a suspended
contractor, a cell cannot be filled past permitted capacity,
and a credit cannot be redeemed twice.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.residual_credits import expire_diversion_credit as expire_diversion_credit
from sortmark.residual_credits import issue_diversion_credit as issue_diversion_credit
from sortmark.residual_credits import redeem_diversion_credit as redeem_diversion_credit
from sortmark.residual_monitoring import record_gas_flare_reading as record_gas_flare_reading
from sortmark.residual_monitoring import record_leachate_sample as record_leachate_sample
from sortmark.residual_rules import (
    _require_bp,
    cell_remaining_kg,
    diversion_rate_bp,
    diversion_shortfall_kg,
    price_disposal_load,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "accept_disposal_load",
    "close_diversion_target",
    "dispatch_disposal_load",
    "expire_diversion_credit",
    "issue_diversion_credit",
    "record_gas_flare_reading",
    "record_leachate_sample",
    "redeem_diversion_credit",
    "reject_disposal_load",
    "void_disposal_load",
]


_check_facility = require_at_facility


def dispatch_disposal_load(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    stream_id: int,
    contractor_id: int,
    dispatched_on: str,
    net_kg: int,
    contamination_bp: int = 0,
    cell_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a priced residual load to a disposal contractor.

    The stream must be active and the contractor in good standing;
    a named cell must still be taking waste and have room for the
    load. Pricing, checks and the load record land in one
    transaction, so a refused dispatch leaves no half-priced load.
    The cell fills only when the load is accepted at the gate.
    """
    require_date("dispatched_on", dispatched_on)
    require_positive("net_kg", net_kg)
    _require_bp("contamination_bp", contamination_bp)
    with store.transaction():
        stream = get_record(store, registry, "residual-stream", stream_id)
        _check_facility(stream, facility_id, "stream")
        if str(stream["status"]) != "active":
            raise ConflictError(f"stream {stream['code']} is {stream['status']}")
        contractor = get_record(store, registry, "disposal-contractor", contractor_id)
        _check_facility(contractor, facility_id, "contractor")
        if str(contractor["status"]) != "active":
            raise ConflictError(f"contractor {contractor['code']} is {contractor['status']}")
        if cell_id is not None:
            cell = get_record(store, registry, "landfill-cell", cell_id)
            _check_facility(cell, facility_id, "cell")
            if str(cell["status"]) not in ("open", "filling"):
                raise ConflictError(f"cell {cell['code']} is {cell['status']}")
            remaining = cell_remaining_kg(row_int(cell, "capacity_kg"), row_int(cell, "filled_kg"))
            if net_kg > remaining:
                raise ConflictError(
                    f"cell {cell['code']} has {remaining} kg left, cannot take {net_kg}"
                )
        price = price_disposal_load(
            net_kg,
            contamination_bp,
            row_int(stream, "contamination_limit_bp"),
            row_int(contractor, "gate_fee_cents_per_tonne"),
            row_int(contractor, "haul_cents_per_tonne"),
            row_int(contractor, "tax_cents_per_tonne"),
        )
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "stream_id": stream_id,
            "contractor_id": contractor_id,
            "dispatched_on": dispatched_on,
            "net_kg": net_kg,
            "contamination_bp": contamination_bp,
            **price,
        }
        if cell_id is not None:
            values["cell_id"] = cell_id
        load = create_record(store, registry, "disposal-load", values, actor=actor)
    return {"load": load, "price": price}


def accept_disposal_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Accept a dispatched load at the gate, filling its cell.

    Capacity is checked again inside the transaction: another
    load may have filled the cell since dispatch. The fill, the
    cell moving to filling and the load acceptance land together
    or not at all.
    """
    with store.transaction():
        load = get_record(store, registry, "disposal-load", load_id)
        if str(load["status"]) != "dispatched":
            raise ConflictError(f"load {load['code']} is {load['status']}")
        cell: dict[str, object] | None = None
        cell_id = load.get("cell_id")
        if isinstance(cell_id, int):
            cell = get_record(store, registry, "landfill-cell", cell_id)
            if str(cell["status"]) not in ("open", "filling"):
                raise ConflictError(f"cell {cell['code']} is {cell['status']}")
            remaining = cell_remaining_kg(row_int(cell, "capacity_kg"), row_int(cell, "filled_kg"))
            net_kg = row_int(load, "net_kg")
            if net_kg > remaining:
                raise ConflictError(
                    f"cell {cell['code']} has {remaining} kg left, cannot take {net_kg}"
                )
            cell = update_record(
                store,
                registry,
                "landfill-cell",
                cell_id,
                {"filled_kg": row_int(cell, "filled_kg") + net_kg},
                actor=actor,
            )
            if str(cell["status"]) == "open":
                cell = transition_record(
                    store, registry, "landfill-cell", cell_id, "filling", actor=actor
                )
        accepted = transition_record(
            store, registry, "disposal-load", load_id, "accepted", actor=actor
        )
    return {"load": accepted, "cell": cell}


def reject_disposal_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Reject a dispatched load at the gate; the cell never fills."""
    with store.transaction():
        load = get_record(store, registry, "disposal-load", load_id)
        if str(load["status"]) != "dispatched":
            raise ConflictError(f"load {load['code']} is {load['status']}")
        rejected = transition_record(
            store, registry, "disposal-load", load_id, "rejected", actor=actor
        )
    return {"load": rejected}


def void_disposal_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a load, returning its weight to the cell if accepted.

    Voiding is the correction path for a load recorded in error:
    an accepted load gives its kilograms back to the cell in the
    same transaction, so filled weight always equals the sum of
    live accepted loads.
    """
    with store.transaction():
        load = get_record(store, registry, "disposal-load", load_id)
        if str(load["status"]) == "void":
            raise ConflictError(f"load {load['code']} is already void")
        cell: dict[str, object] | None = None
        cell_id = load.get("cell_id")
        if str(load["status"]) == "accepted" and isinstance(cell_id, int):
            cell = get_record(store, registry, "landfill-cell", cell_id)
            filled = row_int(cell, "filled_kg") - row_int(load, "net_kg")
            if filled < 0:
                raise ConflictError(f"cell {cell['code']} filled weight would go negative")
            cell = update_record(
                store, registry, "landfill-cell", cell_id, {"filled_kg": filled}, actor=actor
            )
        voided = transition_record(store, registry, "disposal-load", load_id, "void", actor=actor)
    return {"load": voided, "cell": cell}


def close_diversion_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    inbound_kg: int,
    diverted_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a diversion target met or missed on its actuals.

    Meeting a diversion target means diverting at least the
    target share of inbound weight; the shortfall in kilograms
    is reported either way so a miss is sized, not just named.
    """
    require_non_negative("inbound_kg", inbound_kg)
    require_non_negative("diverted_kg", diverted_kg)
    rate = diversion_rate_bp(diverted_kg, inbound_kg)
    with store.transaction():
        target = get_record(store, registry, "diversion-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"diversion target {target['code']} is {target['status']}")
        update_record(
            store,
            registry,
            "diversion-target",
            target_id,
            {"inbound_kg": inbound_kg, "diverted_kg": diverted_kg},
            actor=actor,
        )
        outcome = "met" if rate >= row_int(target, "target_bp") else "missed"
        closed = transition_record(
            store, registry, "diversion-target", target_id, outcome, actor=actor
        )
    return {
        "target": closed,
        "outcome": outcome,
        "diversion_bp": rate,
        "shortfall_kg": diversion_shortfall_kg(
            inbound_kg, row_int(target, "target_bp"), diverted_kg
        ),
    }
