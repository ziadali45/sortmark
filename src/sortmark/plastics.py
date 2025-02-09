"""Plastics rules: bale grading, sampling, wash, flake, pellets.

Checks and writes share one transaction so a bale cannot be
washed twice, flake cannot be extruded past what was made,
and a pellet lot is priced by the resin that was active when
it was produced. Weights are integer kilograms (samples
integer grams), money integer cents and shares integer basis
points; every division rounds half up exactly once through
the shared money helpers, and reported yields floor so
recovery is never overstated. Reports live in
:mod:`sortmark.plastics_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.records import record_in_status as _record_in_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp

BALE_GRADE_SHARES_BP = {
    "premium": BP_WHOLE,
    "standard": 9000,
    "downgrade": 7000,
    "reject": 0,
}
"""Share of resin bale price each contamination grade earns."""


def net_kg_after_contamination(gross_kg: int, contamination_bp: int) -> int:
    """Usable kilograms once contamination is taken out.

    Rounding is half up, once, at the bale: 1,001 kg at
    333 bp contamination leaves 968 kg, not a floored 967.
    """
    require_non_negative("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    return div_half_up(gross_kg * (BP_WHOLE - contamination_bp), BP_WHOLE)


def contamination_kg(gross_kg: int, contamination_bp: int) -> int:
    """Kilograms rejected as contamination from a gross bale."""
    require_non_negative("gross_kg", gross_kg)
    return gross_kg - net_kg_after_contamination(gross_kg, contamination_bp)


def over_contamination_limit(contamination_bp: int, limit_bp: int) -> bool:
    """Whether contamination passes a resin limit; at limit passes."""
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    return contamination_bp > limit_bp


def bale_grade_for_contamination(contamination_bp: int) -> str:
    """Bale grade from contamination in basis points.

    Clean bales at 300 bp or under are premium, sound ones
    to 800 bp standard, dirty but workable ones to 1500 bp
    downgrade, and anything dirtier is reject grade. Band
    edges belong to the better grade: exactly 800 bp is
    still standard.
    """
    require_percent_bp("contamination_bp", contamination_bp)
    if contamination_bp <= 300:
        return "premium"
    if contamination_bp <= 800:
        return "standard"
    if contamination_bp <= 1500:
        return "downgrade"
    return "reject"


def bale_grade_share_bp(bale_grade: str) -> int:
    """Share of resin bale price a grade earns, in bp."""
    share = BALE_GRADE_SHARES_BP.get(bale_grade)
    if share is None:
        raise ValidationError(f"unknown bale grade {bale_grade}")
    return share


def bale_value_cents(net_kg: int, price_cents_per_kg: int, bale_grade: str) -> int:
    """Bale value at resin price and grade share, half up once.

    The share applies to the whole bale value in one
    rounding: 920 kg at 35 cents and the standard 9000 bp
    share is 28,980 cents, not a per-kilogram rounding.
    """
    require_non_negative("net_kg", net_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    share_bp = bale_grade_share_bp(bale_grade)
    return div_half_up(net_kg * price_cents_per_kg * share_bp, BP_WHOLE)


def effective_bale_price_cents_per_kg(price_cents_per_kg: int, bale_grade: str) -> int:
    """Resin bale price after the grade share, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * bale_grade_share_bp(bale_grade), BP_WHOLE)


def sample_contamination_bp(sample_grams: int, contaminant_grams: int) -> int:
    """Contaminant share of a gram sample in bp, floored.

    Flooring keeps a borderline sample honest: 37 g of
    contaminant in a 1,000 g sample is 370 bp exactly, and
    1 g in 3 g reports 3333 bp, never a rounded-up 3334.
    """
    require_positive("sample_grams", sample_grams)
    require_non_negative("contaminant_grams", contaminant_grams)
    if contaminant_grams > sample_grams:
        raise ValidationError("contaminant_grams cannot exceed sample_grams")
    return ratio_bp(contaminant_grams, sample_grams)


def sample_verdict(contamination_bp: int, limit_bp: int) -> str:
    """Sample verdict against a resin contamination limit.

    At or under the limit passes, within 500 bp past it is
    marginal (washable at a discount), and beyond that the
    bale fails sampling outright.
    """
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    if contamination_bp <= limit_bp:
        return "pass"
    if contamination_bp <= limit_bp + 500:
        return "marginal"
    return "fail"


def wash_loss_kg(input_kg: int, washed_kg: int) -> int:
    """Kilograms lost in washing; output past input refused."""
    require_non_negative("input_kg", input_kg)
    require_non_negative("washed_kg", washed_kg)
    if washed_kg > input_kg:
        raise ValidationError("washed_kg cannot exceed input_kg")
    return input_kg - washed_kg


def wash_loss_bp(input_kg: int, washed_kg: int) -> int:
    """Wash loss as a floored bp share of wash input."""
    require_positive("input_kg", input_kg)
    return ratio_bp(wash_loss_kg(input_kg, washed_kg), input_kg)


def wash_yield_bp(input_kg: int, washed_kg: int) -> int:
    """Washed share of wash input in bp, floored."""
    require_positive("input_kg", input_kg)
    wash_loss_kg(input_kg, washed_kg)
    return ratio_bp(washed_kg, input_kg)


def throughput_kg_per_hour(input_kg: int, minutes: int) -> int:
    """Line throughput in kilograms per hour, half up."""
    require_non_negative("input_kg", input_kg)
    require_positive("minutes", minutes)
    return div_half_up(input_kg * 60, minutes)


def flake_waste_kg(input_kg: int, flake_kg: int, fines_kg: int) -> int:
    """Unrecovered remainder of a flaking batch.

    Flake and fines past the input are refused rather than
    reported as negative waste, so a batch can never yield
    more than the washed bale that fed it.
    """
    require_non_negative("input_kg", input_kg)
    require_non_negative("flake_kg", flake_kg)
    require_non_negative("fines_kg", fines_kg)
    if flake_kg + fines_kg > input_kg:
        raise ValidationError("flake and fines cannot exceed input_kg")
    return input_kg - flake_kg - fines_kg


def flake_yield_bp(input_kg: int, flake_kg: int) -> int:
    """Saleable flake share of batch input in bp, floored."""
    require_positive("input_kg", input_kg)
    require_non_negative("flake_kg", flake_kg)
    if flake_kg > input_kg:
        raise ValidationError("flake_kg cannot exceed input_kg")
    return ratio_bp(flake_kg, input_kg)


def fines_share_bp(input_kg: int, fines_kg: int) -> int:
    """Fines share of batch input in bp, floored."""
    require_positive("input_kg", input_kg)
    require_non_negative("fines_kg", fines_kg)
    if fines_kg > input_kg:
        raise ValidationError("fines_kg cannot exceed input_kg")
    return ratio_bp(fines_kg, input_kg)


def dry_flake_kg(flake_kg: int, moisture_bp: int) -> int:
    """Dry kilograms in a flake batch, rounded half up once."""
    require_non_negative("flake_kg", flake_kg)
    require_percent_bp("moisture_bp", moisture_bp)
    return div_half_up(flake_kg * (BP_WHOLE - moisture_bp), BP_WHOLE)


def flake_value_cents(flake_kg: int, price_cents_per_kg: int) -> int:
    """Value of a flake batch at the resin flake price."""
    require_non_negative("flake_kg", flake_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return flake_kg * price_cents_per_kg


def extrusion_scrap_kg(input_kg: int, pellet_kg: int) -> int:
    """Extrusion scrap; pellets past input refused."""
    require_non_negative("input_kg", input_kg)
    require_non_negative("pellet_kg", pellet_kg)
    if pellet_kg > input_kg:
        raise ValidationError("pellet_kg cannot exceed input_kg")
    return input_kg - pellet_kg


def extrusion_yield_bp(input_kg: int, pellet_kg: int) -> int:
    """Pellet share of extrusion input in bp, floored."""
    require_positive("input_kg", input_kg)
    extrusion_scrap_kg(input_kg, pellet_kg)
    return ratio_bp(pellet_kg, input_kg)


def stage_recovery_bp(output_kg: int, gross_kg: int) -> int:
    """Any stage output as a floored bp share of gross bale kg.

    Uncapped in the shared helper, but a stage cannot report
    more than the bale it came from, so output past gross
    is refused here.
    """
    require_non_negative("output_kg", output_kg)
    require_positive("gross_kg", gross_kg)
    if output_kg > gross_kg:
        raise ValidationError("output_kg cannot exceed gross_kg")
    return ratio_bp(output_kg, gross_kg)


def pellet_purity_band_bp(purity_bp: int) -> int:
    """Share of resin pellet price a lot earns at its purity.

    Clean pellets at 9800 bp or better earn the full resin
    price, 9300 bp or better nine tenths, and anything
    dirtier three quarters, so residual contamination is
    priced into the lot rather than argued over at dispatch.
    """
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9800:
        return BP_WHOLE
    if purity_bp >= 9300:
        return 9000
    return 7500


def pellet_value_cents(weight_kg: int, price_cents_per_kg: int, purity_bp: int) -> int:
    """Pellet lot value at resin price and purity band, half up.

    The band share applies to the whole lot value in one
    rounding: 333 kg at 85 cents and the 9000 bp band is
    25,475 cents (333 x 85 x 0.9 = 25,474.5, half up).
    """
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    band_bp = pellet_purity_band_bp(purity_bp)
    return div_half_up(weight_kg * price_cents_per_kg * band_bp, BP_WHOLE)


def effective_pellet_price_cents_per_kg(price_cents_per_kg: int, purity_bp: int) -> int:
    """Resin pellet price after the purity band, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * pellet_purity_band_bp(purity_bp), BP_WHOLE)


def melt_flow_band(melt_flow_tenths: int) -> str:
    """Melt-flow band from an index stored in tenths of g/10min.

    Stiff extrusion grades run under 1.0, general moulding
    grades to 3.0, easy-flow grades to 8.0, and anything
    faster is high-flow. Band edges belong to the slower
    band: exactly 30 tenths is still moulding.
    """
    require_non_negative("melt_flow_tenths", melt_flow_tenths)
    if melt_flow_tenths < 10:
        return "extrusion"
    if melt_flow_tenths <= 30:
        return "moulding"
    if melt_flow_tenths <= 80:
        return "easy_flow"
    return "high_flow"


def shipment_value_cents(weight_kg: int, price_cents_per_kg: int) -> int:
    """Value of a plastic shipment at its agreed price."""
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return weight_kg * price_cents_per_kg


def price_cents_per_tonne(price_cents_per_kg: int) -> int:
    """A per-kilogram price restated per tonne, exact."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return price_cents_per_kg * 1000


def value_per_tonne_cents(total_cents: int, weight_kg: int) -> int:
    """Realised value per tonne of a lot, rounded half up."""
    require_non_negative("total_cents", total_cents)
    require_positive("weight_kg", weight_kg)
    return div_half_up(total_cents * 1000, weight_kg)


def margin_cents(sale_cents: int, cost_cents: int) -> int:
    """Sale less cost in cents; negative when a stage loses money."""
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    return sale_cents - cost_cents


def margin_bp(sale_cents: int, cost_cents: int) -> int:
    """Margin as floored bp of sale; zero sale reports zero.

    A losing stage reports a negative share through the
    half-up helper rather than the floored ratio, so the
    sign is never rounded away.
    """
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    if sale_cents == 0:
        return 0
    return div_half_up((sale_cents - cost_cents) * BP_WHOLE, sale_cents)


def _bale_at_facility(
    store: Store, registry: SpecRegistry, bale_id: int, facility_id: int
) -> dict[str, object]:
    """Fetch a bale, refusing one received at another facility."""
    bale = get_record(store, registry, "plastic-bale", bale_id)
    require_at_facility(bale, facility_id, "plastic bale")
    return bale


def receive_plastic_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    resin_id: int,
    received_on: str,
    gross_kg: int,
    contamination_bp: int,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive a plastic bale against an active resin type.

    Grade, net kilograms and value are derived from the
    declared contamination at the gate and snapshotted on
    the bale. A bale past its resin contamination limit is
    still recorded, then graded and rejected in the same
    transaction, so the gate decision and the kilograms
    behind it are never separated. A bale inside the limit
    moves to graded, ready for sampling and washing.
    """
    require_date("received_on", received_on)
    require_positive("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    grade = bale_grade_for_contamination(contamination_bp)
    net_kg = net_kg_after_contamination(gross_kg, contamination_bp)
    with store.transaction():
        resin = _record_in_status(
            store, registry, "resin-type", resin_id, ("active",), "resin type"
        )
        price = row_int(resin, "bale_price_cents_per_kg")
        total = bale_value_cents(net_kg, price, grade)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "resin_id": resin_id,
            "received_on": received_on,
            "gross_kg": gross_kg,
            "contamination_bp": contamination_bp,
            "net_kg": net_kg,
            "bale_grade": grade,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if party_id is not None:
            values["party_id"] = party_id
        bale = create_record(store, registry, "plastic-bale", values, actor=actor)
        rejected = over_contamination_limit(
            contamination_bp, row_int(resin, "contamination_limit_bp")
        )
        bale = transition_record(
            store, registry, "plastic-bale", row_int(bale, "id"), "graded", actor=actor
        )
        if rejected:
            bale = transition_record(
                store, registry, "plastic-bale", row_int(bale, "id"), "rejected", actor=actor
            )
    return {
        "bale": bale,
        "bale_grade": grade,
        "net_kg": net_kg,
        "contamination_kg": gross_kg - net_kg,
        "price_cents_per_kg": price,
        "effective_price_cents_per_kg": effective_bale_price_cents_per_kg(price, grade),
        "total_cents": total,
        "rejected": rejected,
    }


def record_contamination_sample(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bale_id: int,
    sampled_on: str,
    sample_grams: int,
    contaminant_grams: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Sample a graded bale and verdict it against its resin.

    The gram sample is converted to basis points and judged
    against the resin limit snapshotted through the bale,
    inside one transaction, so a sample can never verdict a
    bale that was rejected or received elsewhere.
    """
    require_date("sampled_on", sampled_on)
    measured_bp = sample_contamination_bp(sample_grams, contaminant_grams)
    with store.transaction():
        bale = _bale_at_facility(store, registry, bale_id, facility_id)
        if str(bale["status"]) not in ("received", "graded"):
            raise ConflictError(f"plastic bale {bale['code']} is {bale['status']}")
        resin = get_record(store, registry, "resin-type", row_int(bale, "resin_id"))
        limit_bp = row_int(resin, "contamination_limit_bp")
        verdict = sample_verdict(measured_bp, limit_bp)
        sample = create_record(
            store,
            registry,
            "contamination-sample",
            {
                "code": code,
                "facility_id": facility_id,
                "bale_id": bale_id,
                "sampled_on": sampled_on,
                "sample_grams": sample_grams,
                "contaminant_grams": contaminant_grams,
                "contamination_bp": measured_bp,
                "verdict": verdict,
            },
            actor=actor,
        )
    return {
        "sample": sample,
        "contamination_bp": measured_bp,
        "limit_bp": limit_bp,
        "verdict": verdict,
    }
