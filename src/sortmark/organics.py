"""Organics operations: feedstock, windrows, compost, biogas.

Checks and writes share one transaction so a windrow cannot be
formed from batches that were never accepted, a screening
cannot yield more than went in, and a dispatch cannot draw
compost the windrow does not hold. Weights are integer
kilograms, shares integer basis points, temperatures tenths
of a degree Celsius and money integer cents. Reports live in
:mod:`sortmark.organics_reports`.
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
from sortmark.validation import days_between, require_date

MOISTURE_IDEAL_MIN_BP = 4500
MOISTURE_IDEAL_MAX_BP = 6000
CONTAMINATION_REJECT_BP = 500
CONTAMINATION_QUARANTINE_BP = 200
SANITISING_MIN_C_X10 = 550
OVERHEATING_C_X10 = 750
TURNING_INTERVAL_DAYS = 3
GRADE_MULTIPLIER_BP = {
    "premium": 12500,
    "standard": 10000,
    "soil_conditioner": 7500,
    "mulch": 5000,
}


def _require_bp(name: str, value: int) -> int:
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def dry_matter_kg(wet_kg: int, moisture_bp: int) -> int:
    """Dry matter in a wet batch, rounded half up to whole kg."""
    require_non_negative("wet_kg", wet_kg)
    _require_bp("moisture_bp", moisture_bp)
    return div_half_up(wet_kg * (10000 - moisture_bp), 10000)


def water_kg(wet_kg: int, moisture_bp: int) -> int:
    """Water carried in a wet batch: the rest of the wet weight."""
    return wet_kg - dry_matter_kg(wet_kg, moisture_bp)


def moisture_verdict(moisture_bp: int) -> str:
    """Composting moisture standing for a batch or windrow.

    Below 35 percent the pile stalls dry; 45 to 60 percent is
    the working band; past 70 percent air cannot move through
    the pile and it turns anaerobic.
    """
    _require_bp("moisture_bp", moisture_bp)
    if moisture_bp < 3500:
        return "dry"
    if moisture_bp < MOISTURE_IDEAL_MIN_BP:
        return "lean"
    if moisture_bp <= MOISTURE_IDEAL_MAX_BP:
        return "ideal"
    if moisture_bp <= 7000:
        return "wet"
    return "saturated"


def cn_ratio_x100(carbon_bp: int, nitrogen_bp: int) -> int:
    """Carbon to nitrogen ratio times one hundred, half up.

    A 30:1 mix reports 3000, so the ratio stays an exact
    integer beside the basis-point shares it came from.
    """
    _require_bp("carbon_bp", carbon_bp)
    require_positive("nitrogen_bp", nitrogen_bp)
    _require_bp("nitrogen_bp", nitrogen_bp)
    return div_half_up(carbon_bp * 100, nitrogen_bp)


def cn_verdict(ratio_x100: int) -> str:
    """Standing of a C:N ratio: ideal is 25:1 to 35:1."""
    require_non_negative("ratio_x100", ratio_x100)
    if ratio_x100 < 2000:
        return "nitrogen_rich"
    if ratio_x100 < 2500:
        return "lean"
    if ratio_x100 <= 3500:
        return "ideal"
    if ratio_x100 <= 4500:
        return "carbon_heavy"
    return "stalled"


def blend_moisture_bp(parts: tuple[tuple[int, int], ...]) -> int:
    """Moisture of a blend of (wet_kg, moisture_bp) parts, half up."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_kg = 0
    weighted = 0
    for wet_kg, moisture_bp in parts:
        require_non_negative("wet_kg", wet_kg)
        _require_bp("moisture_bp", moisture_bp)
        total_kg += wet_kg
        weighted += wet_kg * moisture_bp
    require_positive("total_kg", total_kg)
    return div_half_up(weighted, total_kg)


def blend_cn_x100(parts: tuple[tuple[int, int, int], ...]) -> int:
    """C:N ratio x100 of (wet_kg, carbon_bp, nitrogen_bp) parts.

    Carbon and nitrogen masses are summed over the blend before
    dividing, so a heavy wet part counts for what it carries,
    not as one vote beside a light dry one.
    """
    if not parts:
        raise ValidationError("blend needs at least one part")
    carbon_mass = 0
    nitrogen_mass = 0
    for wet_kg, carbon_bp, nitrogen_bp in parts:
        require_non_negative("wet_kg", wet_kg)
        _require_bp("carbon_bp", carbon_bp)
        _require_bp("nitrogen_bp", nitrogen_bp)
        carbon_mass += wet_kg * carbon_bp
        nitrogen_mass += wet_kg * nitrogen_bp
    require_positive("nitrogen_mass", nitrogen_mass)
    return div_half_up(carbon_mass * 100, nitrogen_mass)


def feedstock_verdict(contamination_bp: int, moisture_bp: int) -> str:
    """Gate verdict for an incoming feedstock batch.

    Plastic and glass past five percent, or a load that is
    mostly water, is rejected at the gate. Lesser contamination
    or a very wet or bone-dry load is quarantined for blending
    decisions; the rest is accepted straight to the pad.
    """
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("moisture_bp", moisture_bp)
    if contamination_bp > CONTAMINATION_REJECT_BP or moisture_bp > 8500:
        return "reject"
    if contamination_bp > CONTAMINATION_QUARANTINE_BP:
        return "quarantine"
    if moisture_bp > 7500 or moisture_bp < 2000:
        return "quarantine"
    return "accept"


def woodchip_needed_kg(
    wet_kg: int,
    moisture_bp: int,
    *,
    target_bp: int = 5500,
    chip_moisture_bp: int = 3000,
) -> int:
    """Dry woodchip to blend a wet batch down to target moisture.

    Solves the two-part blend exactly: chip mass is the wet
    excess over target divided by the chip headroom under it.
    A batch already at or under target needs no chip.
    """
    require_non_negative("wet_kg", wet_kg)
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("target_bp", target_bp)
    _require_bp("chip_moisture_bp", chip_moisture_bp)
    if chip_moisture_bp >= target_bp:
        raise ValidationError("chip_moisture_bp must be below target_bp")
    if moisture_bp <= target_bp:
        return 0
    return div_half_up(wet_kg * (moisture_bp - target_bp), target_bp - chip_moisture_bp)


def temperature_verdict(temp_c_x10: int) -> str:
    """Windrow core temperature standing, tenths of a degree.

    Sanitising is 55 to 70 degrees: hot enough to kill weed
    seed and pathogens, short of the overheating band where
    the biology cooks itself and turning is urgent.
    """
    require_non_negative("temp_c_x10", temp_c_x10)
    if temp_c_x10 < 350:
        return "cold"
    if temp_c_x10 < 450:
        return "warming"
    if temp_c_x10 < SANITISING_MIN_C_X10:
        return "active"
    if temp_c_x10 <= 700:
        return "sanitising"
    if temp_c_x10 <= OVERHEATING_C_X10:
        return "hot"
    return "overheating"


def temperature_compliant(temp_c_x10: int) -> bool:
    """True when a reading sits in the sanitising band."""
    return temperature_verdict(temp_c_x10) == "sanitising"


def turning_standing(last_turned_on: str, on_date: str) -> str:
    """Turning standing: overdue, due or ok at a three-day rhythm."""
    days = days_between("last_turned_on", last_turned_on, "on_date", on_date)
    if days < 0:
        raise ValidationError("on_date must not be before last_turned_on")
    if days > TURNING_INTERVAL_DAYS:
        return "overdue"
    if days == TURNING_INTERVAL_DAYS:
        return "due"
    return "ok"


def windrow_age_days(formed_on: str, on_date: str) -> int:
    """Whole days since a windrow was formed."""
    days = days_between("formed_on", formed_on, "on_date", on_date)
    if days < 0:
        raise ValidationError("on_date must not be before formed_on")
    return days


def expected_phase(age_days: int) -> str:
    """Phase a windrow of this age should have reached."""
    require_non_negative("age_days", age_days)
    if age_days < 3:
        return "forming"
    if age_days < 28:
        return "active"
    if age_days < 56:
        return "curing"
    return "mature"


def mass_loss_kg(initial_kg: int, current_kg: int) -> int:
    """Mass lost since forming; negative after heavy watering."""
    require_non_negative("initial_kg", initial_kg)
    require_non_negative("current_kg", current_kg)
    return initial_kg - current_kg


def mass_loss_bp(initial_kg: int, current_kg: int) -> int:
    """Mass loss as basis points of the formed weight, floored."""
    require_positive("initial_kg", initial_kg)
    loss = mass_loss_kg(initial_kg, current_kg)
    if loss >= 0:
        return ratio_bp(loss, initial_kg)
    return -ratio_bp(-loss, initial_kg)


def water_to_add_litres(current_kg: int, moisture_bp: int, *, target_bp: int = 5500) -> int:
    """Litres to water a dry windrow up to target moisture.

    One litre weighs one kilogram, so the same blend equation
    as woodchip runs in reverse against pure water.
    """
    require_non_negative("current_kg", current_kg)
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("target_bp", target_bp)
    if moisture_bp >= target_bp:
        return 0
    return div_half_up(current_kg * (target_bp - moisture_bp), 10000 - target_bp)


def screening_balance_kg(input_kg: int, fine_kg: int, oversize_kg: int, reject_kg: int) -> int:
    """Unaccounted screening mass: input less the three outputs.

    Dust and moisture loss make a small positive balance
    normal; a negative balance means more came off the screen
    than went on and is refused by callers.
    """
    for name, value in (
        ("input_kg", input_kg),
        ("fine_kg", fine_kg),
        ("oversize_kg", oversize_kg),
        ("reject_kg", reject_kg),
    ):
        require_non_negative(name, value)
    return input_kg - fine_kg - oversize_kg - reject_kg


def screening_shares_bp(
    input_kg: int, fine_kg: int, oversize_kg: int, reject_kg: int
) -> dict[str, int]:
    """Fine, oversize, reject and loss shares of screening input."""
    require_positive("input_kg", input_kg)
    balance = screening_balance_kg(input_kg, fine_kg, oversize_kg, reject_kg)
    if balance < 0:
        raise ValidationError("screening outputs exceed input_kg")
    return {
        "fine_bp": ratio_bp(fine_kg, input_kg),
        "oversize_bp": ratio_bp(oversize_kg, input_kg),
        "reject_bp": ratio_bp(reject_kg, input_kg),
        "loss_bp": ratio_bp(balance, input_kg),
        "loss_kg": balance,
    }


def maturity_points(
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
) -> int:
    """Maturity points out of six from a compost quality test.

    Germination and stability carry two points each because
    they decide whether plants thrive; organic matter and a
    dispatch-ready moisture carry one each.
    """
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("organic_matter_bp", organic_matter_bp)
    _require_bp("germination_bp", germination_bp)
    require_non_negative("stability_index", stability_index)
    if stability_index > 10:
        raise ValidationError("stability_index must be between 0 and 10")
    points = 0
    if germination_bp >= 8000:
        points += 2
    elif germination_bp >= 6000:
        points += 1
    if stability_index >= 7:
        points += 2
    elif stability_index >= 5:
        points += 1
    if organic_matter_bp >= 3000:
        points += 1
    if 3000 <= moisture_bp <= 5000:
        points += 1
    return points


def maturity_grade(
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
    pathogen_result: str,
) -> str:
    """Dispatch grade a quality test earns, or why it cannot sell.

    A pathogen failure rejects the batch outright and a pending
    result holds it untested; otherwise maturity points map to
    the same grades dispatch pricing uses.
    """
    if pathogen_result == "fail":
        return "reject"
    if pathogen_result == "pending":
        return "untested"
    if pathogen_result != "pass":
        raise ValidationError(f"unknown pathogen_result {pathogen_result}")
    points = maturity_points(moisture_bp, organic_matter_bp, germination_bp, stability_index)
    if points >= 5:
        return "premium"
    if points >= 3:
        return "standard"
    if points >= 1:
        return "soil_conditioner"
    return "mulch"


def grade_multiplier_bp(grade: str) -> int:
    """Price multiplier for a dispatch grade, in basis points."""
    if grade not in GRADE_MULTIPLIER_BP:
        raise ValidationError(f"unknown compost grade {grade}")
    return GRADE_MULTIPLIER_BP[grade]


def dispatch_total_cents(kg: int, price_cents_per_tonne: int, grade: str) -> int:
    """Dispatch value: per-tonne price scaled by the grade band.

    The tonne value rounds half up once through the money
    helper, then the grade multiplier rounds half up again at
    the dispatch level the invoice will carry.
    """
    base = kg_value_cents(kg, price_cents_per_tonne)
    return div_half_up(base * grade_multiplier_bp(grade), 10000)


def dispatch_net_cents(total_cents: int, haulage_cents: int, levy_bp: int) -> int:
    """Net dispatch value after haulage and a levy share."""
    require_non_negative("total_cents", total_cents)
    require_non_negative("haulage_cents", haulage_cents)
    return total_cents - haulage_cents - bp_share_cents(total_cents, levy_bp)


def digestate_fill_bp(capacity_litres: int, current_litres: int) -> int:
    """Digestate tank fill share in basis points, floored."""
    require_positive("capacity_litres", capacity_litres)
    require_non_negative("current_litres", current_litres)
    if current_litres > capacity_litres:
        raise ValidationError("current_litres cannot exceed capacity_litres")
    return ratio_bp(current_litres, capacity_litres)


def digestate_standing(capacity_litres: int, current_litres: int) -> str:
    """Digestate standing: empty, low, ok or full."""
    fill = digestate_fill_bp(capacity_litres, current_litres)
    if current_litres == 0:
        return "empty"
    if fill <= 1000:
        return "low"
    if fill >= 9500:
        return "full"
    return "ok"


def digestate_headroom_litres(capacity_litres: int, current_litres: int) -> int:
    """Litres a digestate tank can still take."""
    digestate_fill_bp(capacity_litres, current_litres)
    return capacity_litres - current_litres


def _litres_share_kg(current_litres: int, share_bp: int, name: str) -> int:
    """Mass of one share of digestate, one litre weighing one kg."""
    require_non_negative("current_litres", current_litres)
    _require_bp(name, share_bp)
    return div_half_up(current_litres * share_bp, 10000)


def digestate_solids_kg(current_litres: int, solids_bp: int) -> int:
    """Dry solids held in digestate, one litre weighing one kg."""
    return _litres_share_kg(current_litres, solids_bp, "solids_bp")


def days_to_full(capacity_litres: int, current_litres: int, daily_inflow_litres: int) -> int:
    """Whole days until a digestate tank fills, floored."""
    require_positive("daily_inflow_litres", daily_inflow_litres)
    return digestate_headroom_litres(capacity_litres, current_litres) // daily_inflow_litres


def methane_m3(flow_m3: int, methane_bp: int) -> int:
    """Methane volume in a biogas flow, rounded half up."""
    require_non_negative("flow_m3", flow_m3)
    _require_bp("methane_bp", methane_bp)
    return div_half_up(flow_m3 * methane_bp, 10000)


def biogas_energy_kwh(flow_m3: int, methane_bp: int) -> int:
    """Gross energy in a biogas flow at ten kWh per methane m3."""
    return methane_m3(flow_m3, methane_bp) * 10


def biogas_verdict(methane_bp: int, co2_bp: int) -> str:
    """Biogas quality standing from its methane share.

    Past 55 percent methane the gas runs the engine well;
    under 35 percent it will not sustain combustion and goes
    to flare until the digester recovers.
    """
    _require_bp("methane_bp", methane_bp)
    _require_bp("co2_bp", co2_bp)
    if methane_bp + co2_bp > 10000:
        raise ValidationError("methane_bp and co2_bp cannot exceed 10000 together")
    if methane_bp >= 5500:
        return "good"
    if methane_bp >= 4500:
        return "fair"
    if methane_bp >= 3500:
        return "poor"
    return "flare_only"


def flare_required(methane_bp: int, pressure_mbar: int) -> bool:
    """True when gas must flare: too weak to burn or over pressure."""
    _require_bp("methane_bp", methane_bp)
    require_non_negative("pressure_mbar", pressure_mbar)
    return methane_bp < 3500 or pressure_mbar > 30


def nutrient_kg(current_litres: int, nutrient_bp: int) -> int:
    """Nutrient mass in digestate at a stated share, half up."""
    return _litres_share_kg(current_litres, nutrient_bp, "nutrient_bp")


def accept_feedstock(
    store: Store, registry: SpecRegistry, batch_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Gate a received batch: accept, quarantine or reject it.

    The verdict comes from the batch's own contamination and
    moisture, so the gate decision can always be reproduced
    from the stored figures.
    """
    with store.transaction():
        batch = get_record(store, registry, "feedstock-batch", batch_id)
        if str(batch["status"]) not in ("received", "quarantined"):
            raise ConflictError(f"feedstock batch {batch['code']} is {batch['status']}")
        verdict = feedstock_verdict(
            row_int(batch, "contamination_bp"), row_int(batch, "moisture_bp")
        )
        target = {"accept": "accepted", "quarantine": "quarantined", "reject": "rejected"}[verdict]
        if target == str(batch["status"]):
            updated = batch
        else:
            updated = transition_record(
                store, registry, "feedstock-batch", batch_id, target, actor=actor
            )
    return {
        "batch": updated,
        "verdict": verdict,
        "dry_matter_kg": dry_matter_kg(row_int(batch, "wet_kg"), row_int(batch, "moisture_bp")),
        "cn_ratio_x100": (
            cn_ratio_x100(row_int(batch, "carbon_bp"), row_int(batch, "nitrogen_bp"))
            if row_int(batch, "nitrogen_bp")
            else 0
        ),
    }


def form_windrow(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    formed_on: str,
    batch_ids: tuple[int, ...],
    length_m: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Form a windrow from accepted batches in one transaction.

    Every batch must be accepted and at the same facility; the
    windrow starts at the summed wet weight with the blend
    moisture and C:N reported, and each batch is consumed in
    the same transaction, so a refused batch leaves no
    half-formed windrow behind.
    """
    require_date("formed_on", formed_on)
    if not batch_ids:
        raise ValidationError("batch_ids must name at least one batch")
    if len(set(batch_ids)) != len(batch_ids):
        raise ValidationError("batch_ids must not repeat a batch")
    with store.transaction():
        batches = [get_record(store, registry, "feedstock-batch", bid) for bid in batch_ids]
        for batch in batches:
            if str(batch["status"]) != "accepted":
                raise ConflictError(f"feedstock batch {batch['code']} is {batch['status']}")
            if row_int(batch, "facility_id") != facility_id:
                raise ConflictError(f"feedstock batch {batch['code']} is at another facility")
        total_kg = sum(row_int(batch, "wet_kg") for batch in batches)
        require_positive("total_kg", total_kg)
        windrow = create_record(
            store,
            registry,
            "windrow",
            {
                "code": code,
                "facility_id": facility_id,
                "label": label,
                "formed_on": formed_on,
                "initial_kg": total_kg,
                "current_kg": total_kg,
                "length_m": length_m,
            },
            actor=actor,
        )
        for batch in batches:
            transition_record(
                store,
                registry,
                "feedstock-batch",
                row_int(batch, "id"),
                "consumed",
                actor=actor,
            )
        moisture = blend_moisture_bp(
            tuple((row_int(b, "wet_kg"), row_int(b, "moisture_bp")) for b in batches)
        )
        nitrogen = sum(row_int(b, "wet_kg") * row_int(b, "nitrogen_bp") for b in batches)
        ratio = (
            blend_cn_x100(
                tuple(
                    (row_int(b, "wet_kg"), row_int(b, "carbon_bp"), row_int(b, "nitrogen_bp"))
                    for b in batches
                )
            )
            if nitrogen
            else 0
        )
    return {
        "windrow": windrow,
        "batches_consumed": len(batches),
        "initial_kg": total_kg,
        "blend_moisture_bp": moisture,
        "moisture_verdict": moisture_verdict(moisture),
        "blend_cn_x100": ratio,
        "cn_verdict": cn_verdict(ratio) if ratio else "unknown",
    }


def activate_windrow(
    store: Store, registry: SpecRegistry, windrow_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move a forming windrow into its active heating phase."""
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "forming":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        return transition_record(store, registry, "windrow", windrow_id, "active", actor=actor)


def record_turning(
    store: Store,
    registry: SpecRegistry,
    windrow_id: int,
    *,
    code: str,
    turned_on: str,
    operator: str,
    temp_before_c_x10: int,
    temp_after_c_x10: int,
    moisture_bp: int,
    water_added_litres: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a windrow turning, watering it in the same step.

    Only an active or curing windrow is turned. Water added
    lands on the windrow weight at one kilogram per litre, so
    mass loss stays honest after a dry pile is wetted.
    """
    require_date("turned_on", turned_on)
    _require_bp("moisture_bp", moisture_bp)
    require_non_negative("water_added_litres", water_added_litres)
    before_verdict = temperature_verdict(temp_before_c_x10)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) not in ("active", "curing"):
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        if turned_on < str(windrow["formed_on"]):
            raise ValidationError("turned_on must not be before formed_on")
        turning = create_record(
            store,
            registry,
            "windrow-turning",
            {
                "code": code,
                "windrow_id": windrow_id,
                "turned_on": turned_on,
                "operator": operator,
                "temp_before_c_x10": temp_before_c_x10,
                "temp_after_c_x10": temp_after_c_x10,
                "moisture_bp": moisture_bp,
                "water_added_litres": water_added_litres,
            },
            actor=actor,
        )
        current_kg = row_int(windrow, "current_kg") + water_added_litres
        updated = update_record(
            store, registry, "windrow", windrow_id, {"current_kg": current_kg}, actor=actor
        )
    return {
        "turning": turning,
        "windrow": updated,
        "temperature_verdict": before_verdict,
        "compliant": temperature_compliant(temp_before_c_x10),
        "moisture_verdict": moisture_verdict(moisture_bp),
        "mass_loss_bp": mass_loss_bp(row_int(windrow, "initial_kg"), current_kg),
    }


def start_curing(
    store: Store, registry: SpecRegistry, windrow_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Move an active windrow to curing once it is old enough.

    Curing before four weeks risks dispatching immature
    compost, so the age gate is part of the operation, not
    advice beside it.
    """
    require_date("on_date", on_date)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "active":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        age = windrow_age_days(str(windrow["formed_on"]), on_date)
        if age < 28:
            raise ConflictError(f"windrow {windrow['code']} is {age} days old, curing at 28")
        updated = transition_record(store, registry, "windrow", windrow_id, "curing", actor=actor)
    return {"windrow": updated, "age_days": age, "expected_phase": expected_phase(age)}


def record_quality_test(
    store: Store,
    registry: SpecRegistry,
    windrow_id: int,
    *,
    code: str,
    tested_on: str,
    tester: str,
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
    pathogen_result: str = "pending",
    actor: str = "cli",
) -> dict[str, object]:
    """Record a compost quality test against a windrow.

    A pathogen failure on a mature windrow sends it back to
    curing in the same transaction: material that failed
    cannot stay marked ready to screen and sell.
    """
    require_date("tested_on", tested_on)
    grade = maturity_grade(
        moisture_bp, organic_matter_bp, germination_bp, stability_index, pathogen_result
    )
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) in ("forming", "closed", "screened"):
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        test = create_record(
            store,
            registry,
            "compost-quality-test",
            {
                "code": code,
                "windrow_id": windrow_id,
                "tested_on": tested_on,
                "tester": tester,
                "moisture_bp": moisture_bp,
                "organic_matter_bp": organic_matter_bp,
                "germination_bp": germination_bp,
                "stability_index": stability_index,
                "pathogen_result": pathogen_result,
            },
            actor=actor,
        )
        windrow_status = str(windrow["status"])
        if grade == "reject" and windrow_status == "mature":
            windrow = transition_record(
                store, registry, "windrow", windrow_id, "curing", actor=actor
            )
            windrow_status = str(windrow["status"])
    return {
        "test": test,
        "grade": grade,
        "points": maturity_points(moisture_bp, organic_matter_bp, germination_bp, stability_index),
        "windrow_status": windrow_status,
    }


def mature_windrow(
    store: Store, registry: SpecRegistry, windrow_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Mark a curing windrow mature at eight weeks or older."""
    require_date("on_date", on_date)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "curing":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        age = windrow_age_days(str(windrow["formed_on"]), on_date)
        if age < 56:
            raise ConflictError(f"windrow {windrow['code']} is {age} days old, mature at 56")
        updated = transition_record(store, registry, "windrow", windrow_id, "mature", actor=actor)
    return {"windrow": updated, "age_days": age}


def record_screening(
    store: Store,
    registry: SpecRegistry,
    windrow_id: int,
    *,
    code: str,
    screened_on: str,
    operator: str,
    input_kg: int,
    fine_kg: int,
    oversize_kg: int,
    reject_kg: int,
    screen_mm: int = 10,
    actor: str = "cli",
) -> dict[str, object]:
    """Screen a mature windrow and restate what remains.

    Outputs cannot exceed input, and input cannot exceed what
    the windrow holds. The windrow keeps the fine and
    oversize fractions; reject and screening loss leave the
    pad in the same transaction.
    """
    require_date("screened_on", screened_on)
    shares = screening_shares_bp(input_kg, fine_kg, oversize_kg, reject_kg)
    with store.transaction():
        windrow = get_record(store, registry, "windrow", windrow_id)
        if str(windrow["status"]) != "mature":
            raise ConflictError(f"windrow {windrow['code']} is {windrow['status']}")
        current_kg = row_int(windrow, "current_kg")
        if input_kg > current_kg:
            raise ConflictError(
                f"windrow {windrow['code']} holds {current_kg} kg, cannot screen {input_kg}"
            )
        screening = create_record(
            store,
            registry,
            "compost-screening",
            {
                "code": code,
                "windrow_id": windrow_id,
                "screened_on": screened_on,
                "operator": operator,
                "input_kg": input_kg,
                "fine_kg": fine_kg,
                "oversize_kg": oversize_kg,
                "reject_kg": reject_kg,
                "screen_mm": screen_mm,
            },
            actor=actor,
        )
        remaining = current_kg - reject_kg - int(str(shares["loss_kg"]))
        update_record(
            store, registry, "windrow", windrow_id, {"current_kg": remaining}, actor=actor
        )
        updated = transition_record(store, registry, "windrow", windrow_id, "screened", actor=actor)
    return {"screening": screening, "windrow": updated, "shares": shares, "remaining_kg": remaining}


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
