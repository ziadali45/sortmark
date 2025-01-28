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
from sortmark.records import create_record, get_record, row_int
from sortmark.residual_ops import (
    _check_facility,
    accept_disposal_load,
    dispatch_disposal_load,
    expire_diversion_credit,
    issue_diversion_credit,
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
from sortmark.validation import require_date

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
    "redeem_diversion_credit",
    "reject_disposal_load",
    "remaining_residual_kg",
    "residual_rate_bp",
    "tonne_charge_cents",
    "void_disposal_load",
]


def record_leachate_sample(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    cell_id: int,
    sampled_on: str,
    sampler: str,
    ph_x10: int,
    ammonia_mg_l_x10: int,
    cod_mg_l: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a leachate sample, capping a cell that fails.

    A failing sample means the cell leachate is past discharge
    limits, so a cell still taking waste moves to capping in the
    same transaction; no further loads are accepted into it
    until the failure is dealt with outside this record.
    """
    require_date("sampled_on", sampled_on)
    verdict = leachate_verdict(ph_x10, ammonia_mg_l_x10, cod_mg_l)
    with store.transaction():
        cell = get_record(store, registry, "landfill-cell", cell_id)
        _check_facility(cell, facility_id, "cell")
        sample = create_record(
            store,
            registry,
            "leachate-sample",
            {
                "code": code,
                "facility_id": facility_id,
                "cell_id": cell_id,
                "sampled_on": sampled_on,
                "sampler": sampler,
                "ph_x10": ph_x10,
                "ammonia_mg_l_x10": ammonia_mg_l_x10,
                "cod_mg_l": cod_mg_l,
            },
            actor=actor,
        )
        cell_status = str(cell["status"])
        if verdict == "fail" and cell_status in ("open", "filling"):
            cell = transition_record(
                store, registry, "landfill-cell", cell_id, "capping", actor=actor
            )
            cell_status = str(cell["status"])
    return {"sample": sample, "verdict": verdict, "cell_status": cell_status}


def record_gas_flare_reading(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    cell_id: int,
    read_on: str,
    operator: str,
    methane_bp: int,
    flow_m3_per_hour: int,
    flare_temp_c: int,
    uptime_minutes: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a landfill gas flare reading with its verdict.

    The cell must belong to the facility; a closed cell has no
    flare to read. The verdict is computed from the reading and
    returned, never stored, so limits can be restated without
    rewriting history.
    """
    require_date("read_on", read_on)
    require_non_negative("flow_m3_per_hour", flow_m3_per_hour)
    verdict = flare_verdict(methane_bp, flare_temp_c, uptime_minutes)
    with store.transaction():
        cell = get_record(store, registry, "landfill-cell", cell_id)
        _check_facility(cell, facility_id, "cell")
        if str(cell["status"]) == "closed":
            raise ConflictError(f"cell {cell['code']} is closed")
        reading = create_record(
            store,
            registry,
            "gas-flare-reading",
            {
                "code": code,
                "facility_id": facility_id,
                "cell_id": cell_id,
                "read_on": read_on,
                "operator": operator,
                "methane_bp": methane_bp,
                "flow_m3_per_hour": flow_m3_per_hour,
                "flare_temp_c": flare_temp_c,
                "uptime_minutes": uptime_minutes,
            },
            actor=actor,
        )
    return {"reading": reading, "verdict": verdict}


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
