"""Glass cullet logic: colour mix, contamination, sorting, pricing.

Checks and writes share one transaction so a lot cannot be
accepted from a paused source, a bunker cannot be overfilled or
drawn below zero, and a shipment cannot be priced twice. Weights
are integer kilograms, money integer cents and shares integer
basis points; every rounding goes through the money helpers
exactly once. Reports live in :mod:`sortmark.glass_reports`.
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

DOMINANT_COLOUR_MIN_BP = 6000
MOISTURE_LIMIT_BP = 500
MOISTURE_MARGINAL_BP = 400
DEDUCTION_CAP_BP = 5000

# Furnace grade limits in basis points: (total, ceramic, metal).
# Flint is the strictest melt: a ceramic stone that survives the
# furnace ruins a clear bottle, so its allowance is a tenth of
# the aggregate grade, where cullet is road stone by another name.
GRADE_LIMITS_BP: dict[str, tuple[int, int, int]] = {
    "flint": (100, 10, 5),
    "green_container": (200, 25, 10),
    "amber_container": (200, 25, 10),
    "mixed_melt": (500, 100, 50),
    "aggregate": (2000, 500, 200),
}

# Which bunker colours each furnace grade may draw from. A mixed
# bunker can only feed a mixed melt or aggregate; clear cullet is
# too valuable to burn in a green furnace but the melt allows it.
GRADE_COLOURS: dict[str, tuple[str, ...]] = {
    "flint": ("clear",),
    "green_container": ("green", "clear"),
    "amber_container": ("amber", "clear"),
    "mixed_melt": ("clear", "green", "amber", "mixed"),
    "aggregate": ("clear", "green", "amber", "mixed"),
}


def _require_bp(name: str, value: int) -> int:
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def colour_mix_total_bp(clear_bp: int, green_bp: int, amber_bp: int, other_bp: int) -> int:
    """Sum of a lot colour mix; a whole lot totals 10000 bp."""
    _require_bp("clear_bp", clear_bp)
    _require_bp("green_bp", green_bp)
    _require_bp("amber_bp", amber_bp)
    _require_bp("other_bp", other_bp)
    return clear_bp + green_bp + amber_bp + other_bp


def validate_colour_mix(clear_bp: int, green_bp: int, amber_bp: int, other_bp: int) -> int:
    """Refuse a colour mix that does not describe the whole lot."""
    total = colour_mix_total_bp(clear_bp, green_bp, amber_bp, other_bp)
    if total != 10000:
        raise ValidationError(f"colour mix must sum to 10000 bp, got {total}")
    return total


def dominant_colour(clear_bp: int, green_bp: int, amber_bp: int, other_bp: int) -> str:
    """Dominant colour of a mix, or mixed when no colour leads.

    A colour must hold at least sixty percent of the lot to name
    it; a near-even split is honestly mixed, and other glass
    (blue, black, opal) never names a furnace colour.
    """
    validate_colour_mix(clear_bp, green_bp, amber_bp, other_bp)
    shares = (("clear", clear_bp), ("green", green_bp), ("amber", amber_bp))
    colour, share = max(shares, key=lambda item: item[1])
    if share < DOMINANT_COLOUR_MIN_BP:
        return "mixed"
    return colour


def colour_kg(net_kg: int, share_bp: int) -> int:
    """Kilograms of one colour in a lot, rounded half up once."""
    require_non_negative("net_kg", net_kg)
    _require_bp("share_bp", share_bp)
    return div_half_up(net_kg * share_bp, 10000)


def grade_limits_bp(grade: str) -> tuple[int, int, int]:
    """(total, ceramic, metal) contamination limits for a grade."""
    limits = GRADE_LIMITS_BP.get(grade)
    if limits is None:
        raise ValidationError(f"unknown furnace grade {grade}")
    return limits


def grade_accepts_colour(grade: str, colour: str) -> bool:
    """Whether a furnace grade may draw from a bunker colour."""
    grade_limits_bp(grade)
    return colour in GRADE_COLOURS[grade]


def contamination_total_bp(ceramic_bp: int, metal_bp: int, organic_bp: int) -> int:
    """Total measured contamination across the three fractions."""
    _require_bp("ceramic_bp", ceramic_bp)
    _require_bp("metal_bp", metal_bp)
    _require_bp("organic_bp", organic_bp)
    return ceramic_bp + metal_bp + organic_bp


def check_verdict(
    grade: str, ceramic_bp: int, metal_bp: int, organic_bp: int, moisture_bp: int
) -> str:
    """Cullet check verdict: pass, marginal or fail for a grade.

    Fail is any fraction past its grade limit, or moisture past
    the drying limit; marginal is a pass at or beyond eighty
    percent of a limit, so cullet drifting toward the edge is
    visible before a furnace load is refused.
    """
    total_limit, ceramic_limit, metal_limit = grade_limits_bp(grade)
    total = contamination_total_bp(ceramic_bp, metal_bp, organic_bp)
    _require_bp("moisture_bp", moisture_bp)
    if ceramic_bp > ceramic_limit or metal_bp > metal_limit:
        return "fail"
    if total > total_limit or moisture_bp > MOISTURE_LIMIT_BP:
        return "fail"
    if ceramic_bp * 5 >= ceramic_limit * 4 or metal_bp * 5 >= metal_limit * 4:
        return "marginal"
    if total * 5 >= total_limit * 4 or moisture_bp >= MOISTURE_MARGINAL_BP:
        return "marginal"
    return "pass"


def lot_verdict(contamination_bp: int, limit_bp: int) -> str:
    """Gate verdict for an inbound lot against its source limit."""
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("limit_bp", limit_bp)
    if contamination_bp > limit_bp:
        return "rejected"
    if contamination_bp * 5 >= limit_bp * 4 and limit_bp > 0:
        return "marginal"
    return "accepted"


def sorter_yield_bp(accepted_kg: int, input_kg: int) -> int:
    """Accepted share of sorter input in bp, floored."""
    require_non_negative("accepted_kg", accepted_kg)
    require_non_negative("input_kg", input_kg)
    if accepted_kg > input_kg:
        raise ValidationError("accepted_kg cannot exceed input_kg")
    return ratio_bp(accepted_kg, input_kg)


def sorter_reject_bp(reject_kg: int, fines_kg: int, input_kg: int) -> int:
    """Reject plus fines share of sorter input in bp, floored."""
    require_non_negative("reject_kg", reject_kg)
    require_non_negative("fines_kg", fines_kg)
    require_non_negative("input_kg", input_kg)
    if reject_kg + fines_kg > input_kg:
        raise ValidationError("reject_kg plus fines_kg cannot exceed input_kg")
    return ratio_bp(reject_kg + fines_kg, input_kg)


def validate_sort_balance(input_kg: int, accepted_kg: int, reject_kg: int, fines_kg: int) -> int:
    """Refuse a sort run whose outputs do not sum to its input."""
    require_positive("input_kg", input_kg)
    require_non_negative("accepted_kg", accepted_kg)
    require_non_negative("reject_kg", reject_kg)
    require_non_negative("fines_kg", fines_kg)
    total = accepted_kg + reject_kg + fines_kg
    if total != input_kg:
        raise ValidationError(f"sort outputs must sum to input_kg {input_kg}, got {total}")
    return total


def purity_standing(purity_bp: int) -> str:
    """Sorted cullet standing from its measured colour purity."""
    _require_bp("purity_bp", purity_bp)
    if purity_bp >= 9800:
        return "furnace_ready"
    if purity_bp >= 9500:
        return "blend_only"
    if purity_bp >= 9000:
        return "downgrade"
    return "reprocess"


def bunker_headroom_kg(capacity_kg: int, stock_kg: int) -> int:
    """Bunker capacity still free, in kilograms."""
    require_positive("capacity_kg", capacity_kg)
    require_non_negative("stock_kg", stock_kg)
    if stock_kg > capacity_kg:
        raise ValidationError("stock_kg cannot exceed capacity_kg")
    return capacity_kg - stock_kg


def bunker_fill_bp(capacity_kg: int, stock_kg: int) -> int:
    """Filled share of a bunker in basis points, floored."""
    bunker_headroom_kg(capacity_kg, stock_kg)
    return ratio_bp(stock_kg, capacity_kg)


def bunker_standing(capacity_kg: int, stock_kg: int) -> str:
    """Bunker standing: empty, filling, near_full or full."""
    fill = bunker_fill_bp(capacity_kg, stock_kg)
    if stock_kg == 0:
        return "empty"
    if stock_kg == capacity_kg:
        return "full"
    if fill >= 9000:
        return "near_full"
    return "filling"


def stock_after_kg(stock_kg: int, in_kg: int, out_kg: int) -> int:
    """Bunker stock after a movement; never negative."""
    require_non_negative("stock_kg", stock_kg)
    require_non_negative("in_kg", in_kg)
    require_non_negative("out_kg", out_kg)
    result = stock_kg + in_kg - out_kg
    if result < 0:
        raise ValidationError(f"stock would go negative: {stock_kg} + {in_kg} - {out_kg}")
    return result


def contamination_deduction_cents(
    gross_cents: int, contamination_bp: int, allowance_bp: int
) -> int:
    """Deduction for contamination past the grade allowance.

    The excess share of the gross value is deducted, capped at
    half the gross so a dirty shipment is cheap, not free.
    Within the allowance the deduction is exactly zero.
    """
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("allowance_bp", allowance_bp)
    excess = max(contamination_bp - allowance_bp, 0)
    return bp_share_cents(gross_cents, min(excess, DEDUCTION_CAP_BP))


def price_cullet_shipment(
    net_kg: int,
    price_cents_per_tonne: int,
    contamination_bp: int,
    allowance_bp: int,
    haul_cents: int = 0,
) -> dict[str, int]:
    """Price one cullet shipment into its exact cent components.

    Gross value rounds half up once at shipment level from the
    per-tonne price; the contamination deduction rounds once on
    that gross. Net is gross less deduction less haul, and a
    haul larger than the value left is refused rather than
    storing a negative shipment.
    """
    require_positive("net_kg", net_kg)
    require_non_negative("haul_cents", haul_cents)
    gross = kg_value_cents(net_kg, price_cents_per_tonne)
    deduction = contamination_deduction_cents(gross, contamination_bp, allowance_bp)
    net = gross - deduction - haul_cents
    if net < 0:
        raise ValidationError("haul_cents exceeds shipment value after deduction")
    return {
        "gross_cents": gross,
        "deduction_cents": deduction,
        "haul_cents": haul_cents,
        "net_cents": net,
    }


def lot_purchase_cents(net_kg: int, purchase_cents_per_tonne: int) -> int:
    """What an inbound lot costs at its source purchase price."""
    return kg_value_cents(net_kg, purchase_cents_per_tonne)


def virgin_displaced_kg(net_kg: int, cullet_share_bp: int) -> int:
    """Virgin batch displaced by a feed batch, half up once.

    Every kilogram of cullet in the melt displaces a kilogram of
    virgin sand and soda, scaled by the cullet share of the
    batch recipe.
    """
    require_non_negative("net_kg", net_kg)
    _require_bp("cullet_share_bp", cullet_share_bp)
    return div_half_up(net_kg * cullet_share_bp, 10000)


def batch_total_kg(net_kg: int, cullet_share_bp: int) -> int:
    """Whole furnace batch weight implied by its cullet share."""
    require_positive("net_kg", net_kg)
    _require_bp("cullet_share_bp", cullet_share_bp)
    if cullet_share_bp == 0:
        raise ValidationError("cullet_share_bp must be positive")
    return div_half_up(net_kg * 10000, cullet_share_bp)


def recovery_rate_bp(recovered_kg: int, inbound_kg: int) -> int:
    """Recovered share of inbound glass in bp, floored."""
    require_non_negative("recovered_kg", recovered_kg)
    require_non_negative("inbound_kg", inbound_kg)
    if inbound_kg and recovered_kg > inbound_kg:
        raise ValidationError("recovered_kg cannot exceed inbound_kg")
    return ratio_bp(recovered_kg, inbound_kg)


def target_needed_kg(inbound_kg: int, target_bp: int) -> int:
    """Recovered weight a target demands, rounded half up once."""
    require_non_negative("inbound_kg", inbound_kg)
    _require_bp("target_bp", target_bp)
    return div_half_up(inbound_kg * target_bp, 10000)


def target_attainment_bp(recovered_kg: int, inbound_kg: int, target_bp: int) -> int:
    """Attainment of a recovery target in bp; may pass 10000.

    Recovered weight is measured against the weight the target
    demands, floored, so attainment never overstates progress.
    """
    require_non_negative("recovered_kg", recovered_kg)
    needed = target_needed_kg(inbound_kg, target_bp)
    return ratio_bp(recovered_kg, needed)


def recovery_shortfall_kg(inbound_kg: int, target_bp: int, recovered_kg: int) -> int:
    """Extra recovered weight needed to hit a target, else zero."""
    require_non_negative("recovered_kg", recovered_kg)
    return max(target_needed_kg(inbound_kg, target_bp) - recovered_kg, 0)


def _check_facility(row: dict[str, object], facility_id: int, kind: str) -> None:
    if row_int(row, "facility_id") != facility_id:
        raise ConflictError(f"{kind} {row['code']} is at another facility")


def receive_cullet_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    received_on: str,
    net_kg: int,
    clear_bp: int,
    green_bp: int,
    amber_bp: int,
    other_bp: int,
    contamination_bp: int = 0,
    moisture_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound cullet lot and judge it at the gate.

    The colour mix must describe the whole lot and the source
    must be active at this facility. Contamination past the
    source limit rejects the lot in the same transaction that
    records it, so a rejected lot is evidence, not a rumour; a
    marginal lot is accepted but named as marginal.
    """
    require_date("received_on", received_on)
    require_positive("net_kg", net_kg)
    validate_colour_mix(clear_bp, green_bp, amber_bp, other_bp)
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("moisture_bp", moisture_bp)
    with store.transaction():
        source = get_record(store, registry, "cullet-source", source_id)
        _check_facility(source, facility_id, "source")
        if str(source["status"]) != "active":
            raise ConflictError(f"source {source['code']} is {source['status']}")
        verdict = lot_verdict(contamination_bp, row_int(source, "contamination_limit_bp"))
        lot = create_record(
            store,
            registry,
            "cullet-lot",
            {
                "code": code,
                "facility_id": facility_id,
                "source_id": source_id,
                "received_on": received_on,
                "net_kg": net_kg,
                "clear_bp": clear_bp,
                "green_bp": green_bp,
                "amber_bp": amber_bp,
                "other_bp": other_bp,
                "contamination_bp": contamination_bp,
                "moisture_bp": moisture_bp,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        lot = transition_record(
            store, registry, "cullet-lot", row_int(lot, "id"), outcome, actor=actor
        )
    return {
        "lot": lot,
        "verdict": verdict,
        "dominant_colour": dominant_colour(clear_bp, green_bp, amber_bp, other_bp),
        "purchase_cents": lot_purchase_cents(net_kg, row_int(source, "purchase_cents_per_tonne")),
    }


def run_colour_sort(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    bunker_id: int,
    run_on: str,
    operator: str,
    target_colour: str,
    input_kg: int,
    accepted_kg: int,
    reject_kg: int,
    fines_kg: int,
    purity_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Run an accepted lot over the optical sorter into a bunker.

    Outputs must sum to the input exactly, the bunker must hold
    the target colour (a mixed bunker takes any colour) and have
    headroom for the accepted weight. The lot processed weight,
    the bunker stock and the run record land in one transaction;
    a lot sorted to its last kilogram moves to processed.
    """
    require_date("run_on", run_on)
    validate_sort_balance(input_kg, accepted_kg, reject_kg, fines_kg)
    _require_bp("purity_bp", purity_bp)
    if target_colour not in ("clear", "green", "amber"):
        raise ValidationError(f"unknown target colour {target_colour}")
    with store.transaction():
        lot = get_record(store, registry, "cullet-lot", lot_id)
        _check_facility(lot, facility_id, "lot")
        if str(lot["status"]) != "accepted":
            raise ConflictError(f"lot {lot['code']} is {lot['status']}")
        remaining = row_int(lot, "net_kg") - row_int(lot, "processed_kg")
        if input_kg > remaining:
            raise ConflictError(
                f"lot {lot['code']} has {remaining} kg left, cannot sort {input_kg}"
            )
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        _check_facility(bunker, facility_id, "bunker")
        if str(bunker["status"]) != "open":
            raise ConflictError(f"bunker {bunker['code']} is {bunker['status']}")
        if str(bunker["colour"]) not in (target_colour, "mixed"):
            raise ConflictError(
                f"bunker {bunker['code']} holds {bunker['colour']}, not {target_colour}"
            )
        headroom = bunker_headroom_kg(row_int(bunker, "capacity_kg"), row_int(bunker, "stock_kg"))
        if accepted_kg > headroom:
            raise ConflictError(
                f"bunker {bunker['code']} has {headroom} kg headroom, cannot take {accepted_kg}"
            )
        run = create_record(
            store,
            registry,
            "colour-sort-run",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "bunker_id": bunker_id,
                "run_on": run_on,
                "operator": operator,
                "target_colour": target_colour,
                "input_kg": input_kg,
                "accepted_kg": accepted_kg,
                "reject_kg": reject_kg,
                "fines_kg": fines_kg,
                "purity_bp": purity_bp,
            },
            actor=actor,
        )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(row_int(bunker, "stock_kg"), accepted_kg, 0)},
            actor=actor,
        )
        processed = row_int(lot, "processed_kg") + input_kg
        lot = update_record(
            store, registry, "cullet-lot", lot_id, {"processed_kg": processed}, actor=actor
        )
        if processed == row_int(lot, "net_kg"):
            lot = transition_record(store, registry, "cullet-lot", lot_id, "processed", actor=actor)
    return {
        "run": run,
        "lot": lot,
        "bunker": bunker,
        "yield_bp": sorter_yield_bp(accepted_kg, input_kg),
        "reject_bp": sorter_reject_bp(reject_kg, fines_kg, input_kg),
        "purity_standing": purity_standing(purity_bp),
    }
