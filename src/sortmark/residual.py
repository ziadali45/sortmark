"""Residual disposal logic: pricing, diversion, cells, credits.

Checks and writes share one transaction so a load cannot be
priced against a suspended contractor, a cell cannot be filled
past permitted capacity, and a credit cannot be redeemed twice.
Weights are integer kilograms, money integer cents and shares
integer basis points; every rounding goes through the money
helpers exactly once. Reports live in
:mod:`sortmark.residual_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative
from sortmark.records import get_record, row_int
from sortmark.residual_ops import (
    accept_disposal_load,
    dispatch_disposal_load,
    expire_diversion_credit,
    issue_diversion_credit,
    record_gas_flare_reading,
    record_leachate_sample,
    redeem_diversion_credit,
    reject_disposal_load,
    void_disposal_load,
)
from sortmark.residual_rules import (
    CONTAMINATION_SURCHARGE_CAP_BP,
    FLARE_MARGINAL_METHANE_BP,
    FLARE_MARGINAL_TEMP_C,
    FLARE_MIN_METHANE_BP,
    FLARE_MIN_TEMP_C,
    FLARE_MIN_UPTIME_MINUTES,
    LEACHATE_AMMONIA_MAX_X10,
    LEACHATE_COD_MAX_MG_L,
    LEACHATE_PH_MAX_X10,
    LEACHATE_PH_MIN_X10,
    all_in_rate_cents_per_tonne,
    cell_days_to_full,
    cell_fill_bp,
    cell_remaining_kg,
    cell_standing,
    contamination_excess_bp,
    contamination_surcharge_cents,
    credit_value_cents,
    diversion_rate_bp,
    diversion_shortfall_kg,
    divertible_kg,
    flare_verdict,
    landfill_tax_cents,
    leachate_verdict,
    price_disposal_load,
    remaining_residual_kg,
    residual_rate_bp,
    tonne_charge_cents,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

__all__ = [
    "CONTAMINATION_SURCHARGE_CAP_BP",
    "FLARE_MARGINAL_METHANE_BP",
    "FLARE_MARGINAL_TEMP_C",
    "FLARE_MIN_METHANE_BP",
    "FLARE_MIN_TEMP_C",
    "FLARE_MIN_UPTIME_MINUTES",
    "LEACHATE_AMMONIA_MAX_X10",
    "LEACHATE_COD_MAX_MG_L",
    "LEACHATE_PH_MAX_X10",
    "LEACHATE_PH_MIN_X10",
    "accept_disposal_load",
    "all_in_rate_cents_per_tonne",
    "cell_days_to_full",
    "cell_fill_bp",
    "cell_remaining_kg",
    "cell_standing",
    "contamination_excess_bp",
    "contamination_surcharge_cents",
    "credit_value_cents",
    "dispatch_disposal_load",
    "diversion_rate_bp",
    "diversion_shortfall_kg",
    "divertible_kg",
    "expire_diversion_credit",
    "flare_verdict",
    "issue_diversion_credit",
    "landfill_tax_cents",
    "leachate_verdict",
    "price_disposal_load",
    "record_gas_flare_reading",
    "record_leachate_sample",
    "redeem_diversion_credit",
    "reject_disposal_load",
    "remaining_residual_kg",
    "residual_rate_bp",
    "tonne_charge_cents",
    "void_disposal_load",
]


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


def cap_landfill_cell(
    store: Store,
    registry: SpecRegistry,
    cell_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Cap a cell that is full or no longer taking waste.

    Capping reports the final fill share and remaining capacity
    so the closure record carries its own evidence; a closed
    cell cannot be capped again.
    """
    with store.transaction():
        cell = get_record(store, registry, "landfill-cell", cell_id)
        if str(cell["status"]) not in ("open", "filling"):
            raise ConflictError(f"cell {cell['code']} is {cell['status']}")
        capped = transition_record(
            store, registry, "landfill-cell", cell_id, "capping", actor=actor
        )
    capacity = row_int(cell, "capacity_kg")
    filled = row_int(cell, "filled_kg")
    return {
        "cell": capped,
        "fill_bp": cell_fill_bp(capacity, filled),
        "remaining_kg": cell_remaining_kg(capacity, filled),
        "standing": cell_standing(capacity, filled),
    }
