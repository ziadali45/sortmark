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

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import (
    bp_share_cents,
    div_half_up,
    kg_value_cents,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

CONTAMINATION_SURCHARGE_CAP_BP = 5000


def _require_bp(name: str, value: int) -> int:
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def diversion_rate_bp(diverted_kg: int, inbound_kg: int) -> int:
    """Share of inbound weight diverted from landfill, in bp.

    Floored through :func:`ratio_bp`, so a reported diversion
    rate never overstates performance; no inbound weight reports
    zero rather than dividing.
    """
    require_non_negative("diverted_kg", diverted_kg)
    require_non_negative("inbound_kg", inbound_kg)
    if inbound_kg and diverted_kg > inbound_kg:
        raise ValidationError("diverted_kg cannot exceed inbound_kg")
    return ratio_bp(diverted_kg, inbound_kg)


def residual_rate_bp(diverted_kg: int, inbound_kg: int) -> int:
    """Share of inbound weight still landfilled, in bp."""
    if inbound_kg == 0:
        require_non_negative("diverted_kg", diverted_kg)
        return 0
    return 10000 - diversion_rate_bp(diverted_kg, inbound_kg)


def tonne_charge_cents(net_kg: int, cents_per_tonne: int) -> int:
    """Charge for a weight at a per-tonne rate, rounded half up."""
    return kg_value_cents(net_kg, cents_per_tonne)


def landfill_tax_cents(net_kg: int, tax_cents_per_tonne: int) -> int:
    """Landfill tax on a load at the contractor tax rate."""
    return kg_value_cents(net_kg, tax_cents_per_tonne)


def all_in_rate_cents_per_tonne(
    gate_fee_cents_per_tonne: int,
    haul_cents_per_tonne: int,
    tax_cents_per_tonne: int,
) -> int:
    """Gate fee plus haul plus tax, the full per-tonne cost."""
    require_non_negative("gate_fee_cents_per_tonne", gate_fee_cents_per_tonne)
    require_non_negative("haul_cents_per_tonne", haul_cents_per_tonne)
    require_non_negative("tax_cents_per_tonne", tax_cents_per_tonne)
    return gate_fee_cents_per_tonne + haul_cents_per_tonne + tax_cents_per_tonne


def contamination_excess_bp(contamination_bp: int, limit_bp: int) -> int:
    """Contamination past the stream limit, in bp, never negative."""
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("limit_bp", limit_bp)
    return max(contamination_bp - limit_bp, 0)


def contamination_surcharge_cents(
    net_kg: int,
    contamination_bp: int,
    limit_bp: int,
    gate_fee_cents_per_tonne: int,
) -> int:
    """Surcharge for contamination past the stream limit.

    The excess share of the load is charged again at the gate
    fee: excess basis points of the load gate fee, capped at
    half the gate fee so a dirty load is expensive, not absurd.
    Within the limit the surcharge is exactly zero.
    """
    excess = contamination_excess_bp(contamination_bp, limit_bp)
    gate_fee = tonne_charge_cents(net_kg, gate_fee_cents_per_tonne)
    return bp_share_cents(gate_fee, min(excess, CONTAMINATION_SURCHARGE_CAP_BP))


def price_disposal_load(
    net_kg: int,
    contamination_bp: int,
    limit_bp: int,
    gate_fee_cents_per_tonne: int,
    haul_cents_per_tonne: int,
    tax_cents_per_tonne: int,
) -> dict[str, int]:
    """Price one disposal load into its exact cent components.

    Gate fee, haul and landfill tax each round half up once at
    load level; the contamination surcharge rounds once on the
    gate fee. The total is the sum of the rounded components, so
    it always reconciles with the stored breakdown.
    """
    require_positive("net_kg", net_kg)
    gate_fee = tonne_charge_cents(net_kg, gate_fee_cents_per_tonne)
    haul = tonne_charge_cents(net_kg, haul_cents_per_tonne)
    tax = landfill_tax_cents(net_kg, tax_cents_per_tonne)
    surcharge = contamination_surcharge_cents(
        net_kg, contamination_bp, limit_bp, gate_fee_cents_per_tonne
    )
    return {
        "gate_fee_cents": gate_fee,
        "haul_cents": haul,
        "tax_cents": tax,
        "surcharge_cents": surcharge,
        "total_cents": gate_fee + haul + tax + surcharge,
    }


LEACHATE_PH_MIN_X10 = 60
LEACHATE_PH_MAX_X10 = 90
LEACHATE_AMMONIA_MAX_X10 = 500
LEACHATE_COD_MAX_MG_L = 2000
FLARE_MIN_TEMP_C = 850
FLARE_MARGINAL_TEMP_C = 950
FLARE_MIN_METHANE_BP = 2500
FLARE_MARGINAL_METHANE_BP = 3500
FLARE_MIN_UPTIME_MINUTES = 1200


def cell_remaining_kg(capacity_kg: int, filled_kg: int) -> int:
    """Permitted cell capacity still unfilled, in kilograms."""
    require_positive("capacity_kg", capacity_kg)
    require_non_negative("filled_kg", filled_kg)
    if filled_kg > capacity_kg:
        raise ValidationError("filled_kg cannot exceed capacity_kg")
    return capacity_kg - filled_kg


def cell_fill_bp(capacity_kg: int, filled_kg: int) -> int:
    """Filled share of a landfill cell in basis points, floored."""
    cell_remaining_kg(capacity_kg, filled_kg)
    return ratio_bp(filled_kg, capacity_kg)


def cell_standing(capacity_kg: int, filled_kg: int) -> str:
    """Cell standing: empty, filling, near_full or full."""
    fill = cell_fill_bp(capacity_kg, filled_kg)
    if filled_kg == 0:
        return "empty"
    if filled_kg == capacity_kg:
        return "full"
    if fill >= 9000:
        return "near_full"
    return "filling"


def cell_days_to_full(capacity_kg: int, filled_kg: int, daily_kg: int) -> int:
    """Whole days until a cell fills at a daily rate, floored."""
    require_positive("daily_kg", daily_kg)
    return cell_remaining_kg(capacity_kg, filled_kg) // daily_kg


def divertible_kg(expected_kg: int, divertible_bp: int) -> int:
    """Divertible share of an expected residual weight, half up."""
    require_non_negative("expected_kg", expected_kg)
    _require_bp("divertible_bp", divertible_bp)
    return div_half_up(expected_kg * divertible_bp, 10000)


def remaining_residual_kg(expected_kg: int, divertible_bp: int) -> int:
    """Residual left after diverting the divertible share."""
    return expected_kg - divertible_kg(expected_kg, divertible_bp)


def credit_value_cents(diverted_kg: int, rate_cents_per_tonne: int, bonus_bp: int = 0) -> int:
    """Value of a diversion credit, with an optional scheme bonus.

    The base value rounds half up once at credit level; a bonus
    is a basis-point share of that rounded base, also half up,
    so the stored value reproduces from its inputs exactly.
    """
    _require_bp("bonus_bp", bonus_bp)
    base = kg_value_cents(diverted_kg, rate_cents_per_tonne)
    return base + bp_share_cents(base, bonus_bp)


def diversion_shortfall_kg(inbound_kg: int, target_bp: int, diverted_kg: int) -> int:
    """Extra diverted weight needed to hit a diversion target.

    The target weight rounds half up once; a target already met
    or passed has a shortfall of exactly zero.
    """
    require_non_negative("inbound_kg", inbound_kg)
    _require_bp("target_bp", target_bp)
    require_non_negative("diverted_kg", diverted_kg)
    needed = div_half_up(inbound_kg * target_bp, 10000)
    return max(needed - diverted_kg, 0)


def leachate_verdict(ph_x10: int, ammonia_mg_l_x10: int, cod_mg_l: int) -> str:
    """Leachate verdict: pass, marginal or fail.

    Fail is any reading past its discharge limit; marginal is a
    pass within ten percent of a limit, so a cell drifting toward
    the edge is visible before it breaches.
    """
    require_non_negative("ph_x10", ph_x10)
    require_non_negative("ammonia_mg_l_x10", ammonia_mg_l_x10)
    require_non_negative("cod_mg_l", cod_mg_l)
    if ph_x10 < LEACHATE_PH_MIN_X10 or ph_x10 > LEACHATE_PH_MAX_X10:
        return "fail"
    if ammonia_mg_l_x10 > LEACHATE_AMMONIA_MAX_X10:
        return "fail"
    if cod_mg_l > LEACHATE_COD_MAX_MG_L:
        return "fail"
    if ph_x10 <= LEACHATE_PH_MIN_X10 + 3 or ph_x10 >= LEACHATE_PH_MAX_X10 - 3:
        return "marginal"
    if ammonia_mg_l_x10 * 10 >= LEACHATE_AMMONIA_MAX_X10 * 9:
        return "marginal"
    if cod_mg_l * 10 >= LEACHATE_COD_MAX_MG_L * 9:
        return "marginal"
    return "pass"


def flare_verdict(methane_bp: int, flare_temp_c: int, uptime_minutes: int) -> str:
    """Gas flare verdict: pass, marginal or fail.

    A flare below its destruction temperature or starved of
    methane fails; a hot flare with short uptime is marginal,
    because gas burned for half the day is half the capture.
    """
    _require_bp("methane_bp", methane_bp)
    require_non_negative("flare_temp_c", flare_temp_c)
    require_non_negative("uptime_minutes", uptime_minutes)
    if uptime_minutes > 1440:
        raise ValidationError("uptime_minutes cannot exceed 1440")
    if flare_temp_c < FLARE_MIN_TEMP_C or methane_bp < FLARE_MIN_METHANE_BP:
        return "fail"
    if flare_temp_c < FLARE_MARGINAL_TEMP_C:
        return "marginal"
    if methane_bp < FLARE_MARGINAL_METHANE_BP:
        return "marginal"
    if uptime_minutes < FLARE_MIN_UPTIME_MINUTES:
        return "marginal"
    return "pass"


def _check_facility(row: dict[str, object], facility_id: int, kind: str) -> None:
    if row_int(row, "facility_id") != facility_id:
        raise ConflictError(f"{kind} {row['code']} is at another facility")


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


def issue_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    scheme: str,
    credited_on: str,
    diverted_kg: int,
    rate_cents_per_tonne: int,
    bonus_bp: int = 0,
    expires_on: str = "",
    stream_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a diversion credit priced from its diverted weight.

    A named stream must belong to the facility and not be
    retired; an expiry before the credit date is refused. The
    value is computed once here and stored, so redemption never
    reprices history.
    """
    require_date("credited_on", credited_on)
    require_positive("diverted_kg", diverted_kg)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < credited_on:
            raise ValidationError("expires_on must not be before credited_on")
    value = credit_value_cents(diverted_kg, rate_cents_per_tonne, bonus_bp)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "scheme": scheme,
            "credited_on": credited_on,
            "diverted_kg": diverted_kg,
            "rate_cents_per_tonne": rate_cents_per_tonne,
            "value_cents": value,
            "expires_on": expires_on,
        }
        if stream_id is not None:
            stream = get_record(store, registry, "residual-stream", stream_id)
            _check_facility(stream, facility_id, "stream")
            if str(stream["status"]) == "retired":
                raise ConflictError(f"stream {stream['code']} is retired")
            values["stream_id"] = stream_id
        credit = create_record(store, registry, "diversion-credit", values, actor=actor)
    return {"credit": credit, "value_cents": value}


def redeem_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    credit_id: int,
    *,
    redeemed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Redeem an issued credit before its expiry date.

    Redemption is final: a redeemed credit cannot move again, and
    a credit past expiry must be expired, never quietly redeemed
    late. The stored value is reported unchanged.
    """
    require_date("redeemed_on", redeemed_on)
    with store.transaction():
        credit = get_record(store, registry, "diversion-credit", credit_id)
        if str(credit["status"]) != "issued":
            raise ConflictError(f"credit {credit['code']} is {credit['status']}")
        if redeemed_on < str(credit["credited_on"]):
            raise ValidationError("redeemed_on must not be before credited_on")
        expires_on = str(credit["expires_on"])
        if expires_on and redeemed_on > expires_on:
            raise ConflictError(f"credit {credit['code']} expired on {expires_on}")
        redeemed = transition_record(
            store, registry, "diversion-credit", credit_id, "redeemed", actor=actor
        )
    return {"credit": redeemed, "value_cents": row_int(credit, "value_cents")}


def expire_diversion_credit(
    store: Store,
    registry: SpecRegistry,
    credit_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Expire an issued credit whose expiry date has passed."""
    require_date("on_date", on_date)
    with store.transaction():
        credit = get_record(store, registry, "diversion-credit", credit_id)
        if str(credit["status"]) != "issued":
            raise ConflictError(f"credit {credit['code']} is {credit['status']}")
        expires_on = str(credit["expires_on"])
        if not expires_on:
            raise ConflictError(f"credit {credit['code']} has no expiry date")
        if on_date <= expires_on:
            raise ConflictError(f"credit {credit['code']} runs until {expires_on}")
        expired = transition_record(
            store, registry, "diversion-credit", credit_id, "expired", actor=actor
        )
    return {"credit": expired}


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
