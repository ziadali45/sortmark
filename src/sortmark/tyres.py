"""Tyre rules: wear grading, shred yield, crumb pricing, targets.

Checks and writes share one transaction so a lot cannot be
shredded twice, recovered product cannot pass the grams that
were shredded, and a crumb lot is priced by the source terms
active when it was produced. Weights are integer grams,
money integer cents with prices per kilogram, and shares
integer basis points; every division rounds half up exactly
once through the shared money helpers, and reported yields
floor so recovery is never overstated. Operations live in
:mod:`sortmark.tyres_ops`, reports in
:mod:`sortmark.tyres_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.records import create_record, require_at_facility, row_int
from sortmark.records import record_in_status as _record_in_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp

GRAMS_PER_KG = 1000

WEAR_GRADE_SHARES_BP = {
    "retread": BP_WHOLE,
    "standard": 8500,
    "shred": 6000,
    "reject": 0,
}
"""Share of source lot price each wear grade earns."""


def usable_grams_after_wear(gross_grams: int, wear_bp: int) -> int:
    """Usable grams once worn tread share is taken out.

    Rounding is half up, once, at the lot: 1,001,000 g at
    333 bp wear leaves 967,667 g, not a floored 967,666 g.
    """
    require_non_negative("gross_grams", gross_grams)
    require_percent_bp("wear_bp", wear_bp)
    return div_half_up(gross_grams * (BP_WHOLE - wear_bp), BP_WHOLE)


def worn_grams(gross_grams: int, wear_bp: int) -> int:
    """Grams written off as wear from a gross tyre lot."""
    require_non_negative("gross_grams", gross_grams)
    return gross_grams - usable_grams_after_wear(gross_grams, wear_bp)


def over_wear_limit(wear_bp: int, limit_bp: int) -> bool:
    """Whether wear passes a source limit; at the limit passes."""
    require_percent_bp("wear_bp", wear_bp)
    require_percent_bp("limit_bp", limit_bp)
    return wear_bp > limit_bp


def wear_grade_for_wear(wear_bp: int) -> str:
    """Wear grade from tread wear in basis points.

    Lightly worn lots at 2000 bp or under are retread grade,
    sound ones to 5000 bp standard, heavily worn but
    shreddable ones to 8000 bp shred grade, and anything
    more worn is reject grade. Band edges belong to the
    better grade: exactly 5000 bp is still standard.
    """
    require_percent_bp("wear_bp", wear_bp)
    if wear_bp <= 2000:
        return "retread"
    if wear_bp <= 5000:
        return "standard"
    if wear_bp <= 8000:
        return "shred"
    return "reject"


def wear_grade_share_bp(wear_grade: str) -> int:
    """Share of source lot price a wear grade earns, in bp."""
    share = WEAR_GRADE_SHARES_BP.get(wear_grade)
    if share is None:
        raise ValidationError(f"unknown wear grade {wear_grade}")
    return share


def grams_value_cents(weight_grams: int, price_cents_per_kg: int) -> int:
    """Value of grams at a per-kilogram price, half up once."""
    require_non_negative("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(weight_grams * price_cents_per_kg, GRAMS_PER_KG)


def tyre_lot_value_cents(
    usable_grams: int, price_cents_per_kg: int, wear_grade: str
) -> int:
    """Lot value at source price and grade share, half up once.

    The share applies to the whole lot value in one
    rounding: 600,000 g at 12 cents per kg and the standard
    8500 bp share is 6,120 cents exactly.
    """
    require_non_negative("usable_grams", usable_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    share_bp = wear_grade_share_bp(wear_grade)
    return div_half_up(
        usable_grams * price_cents_per_kg * share_bp, GRAMS_PER_KG * BP_WHOLE
    )


def effective_lot_price_cents_per_kg(price_cents_per_kg: int, wear_grade: str) -> int:
    """Source lot price after the grade share, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * wear_grade_share_bp(wear_grade), BP_WHOLE)


def average_tyre_grams(gross_grams: int, tyre_count: int) -> int:
    """Mean grams per tyre in a lot, rounded half up."""
    require_non_negative("gross_grams", gross_grams)
    require_positive("tyre_count", tyre_count)
    return div_half_up(gross_grams, tyre_count)


def shred_waste_grams(
    input_grams: int, crumb_grams: int, steel_grams: int, fluff_grams: int
) -> int:
    """Unrecovered remainder of a shred batch.

    Crumb, steel and fluff past the input are refused rather
    than reported as negative waste, so a batch can never
    yield more than the usable lot that fed it.
    """
    require_non_negative("input_grams", input_grams)
    require_non_negative("crumb_grams", crumb_grams)
    require_non_negative("steel_grams", steel_grams)
    require_non_negative("fluff_grams", fluff_grams)
    recovered = crumb_grams + steel_grams + fluff_grams
    if recovered > input_grams:
        raise ValidationError("crumb, steel and fluff cannot exceed input_grams")
    return input_grams - recovered


def recovered_grams(crumb_grams: int, steel_grams: int, fluff_grams: int) -> int:
    """Total recovered grams across the three shred outputs."""
    require_non_negative("crumb_grams", crumb_grams)
    require_non_negative("steel_grams", steel_grams)
    require_non_negative("fluff_grams", fluff_grams)
    return crumb_grams + steel_grams + fluff_grams


def shred_share_bp(input_grams: int, output_grams: int) -> int:
    """One shred output as a floored bp share of batch input.

    Flooring keeps a borderline yield honest: 360,000 g of
    crumb from 600,000 g in is 6000 bp exactly, and 1 g in
    3 g reports 3333 bp, never a rounded-up 3334.
    """
    require_positive("input_grams", input_grams)
    require_non_negative("output_grams", output_grams)
    if output_grams > input_grams:
        raise ValidationError("output_grams cannot exceed input_grams")
    return ratio_bp(output_grams, input_grams)


def shred_recovery_bp(
    input_grams: int, crumb_grams: int, steel_grams: int, fluff_grams: int
) -> int:
    """All recovered outputs as a floored bp share of input."""
    require_positive("input_grams", input_grams)
    shred_waste_grams(input_grams, crumb_grams, steel_grams, fluff_grams)
    return ratio_bp(recovered_grams(crumb_grams, steel_grams, fluff_grams), input_grams)


def shred_waste_bp(
    input_grams: int, crumb_grams: int, steel_grams: int, fluff_grams: int
) -> int:
    """Unrecovered share of shred input in bp, floored."""
    require_positive("input_grams", input_grams)
    waste = shred_waste_grams(input_grams, crumb_grams, steel_grams, fluff_grams)
    return ratio_bp(waste, input_grams)


def throughput_grams_per_hour(input_grams: int, minutes: int) -> int:
    """Shredder throughput in grams per hour, half up."""
    require_non_negative("input_grams", input_grams)
    require_positive("minutes", minutes)
    return div_half_up(input_grams * 60, minutes)


def stage_recovery_bp(output_grams: int, gross_grams: int) -> int:
    """Any stage output as a floored bp share of gross lot grams."""
    require_non_negative("output_grams", output_grams)
    require_positive("gross_grams", gross_grams)
    if output_grams > gross_grams:
        raise ValidationError("output_grams cannot exceed gross_grams")
    return ratio_bp(output_grams, gross_grams)


def mesh_band(mesh_size: int) -> str:
    """Crumb mesh band from a sieve mesh number.

    Coarse chip runs under 20 mesh, standard crumb to 39,
    fine crumb to 79, and 80 mesh or finer is powder. Band
    edges belong to the finer band: exactly 40 is fine.
    """
    require_non_negative("mesh_size", mesh_size)
    if mesh_size < 20:
        return "coarse"
    if mesh_size < 40:
        return "standard"
    if mesh_size < 80:
        return "fine"
    return "powder"


def mesh_share_bp(mesh_size: int) -> int:
    """Share of source crumb price a mesh band earns, in bp.

    Finer grinding costs more and sells for more, so powder
    earns above the source price while coarse chip earns
    four fifths of it.
    """
    band = mesh_band(mesh_size)
    shares = {"coarse": 8000, "standard": BP_WHOLE, "fine": 11500, "powder": 13000}
    return shares[band]


def crumb_purity_band_bp(purity_bp: int) -> int:
    """Share of source crumb price a lot earns at its purity.

    Clean crumb at 9800 bp or better earns the full price,
    9500 bp or better 9200 bp of it, 9200 bp or better
    8500 bp, and anything dirtier 7000 bp, so steel and
    fibre left in the crumb are priced into the lot.
    """
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9800:
        return BP_WHOLE
    if purity_bp >= 9500:
        return 9200
    if purity_bp >= 9200:
        return 8500
    return 7000


def crumb_value_cents(
    weight_grams: int, price_cents_per_kg: int, mesh_size: int, purity_bp: int
) -> int:
    """Crumb value at mesh and purity shares, half up once.

    Both shares apply to the whole lot value in one
    rounding: 360,000 g at 45 cents per kg, fine mesh and
    the 9200 bp purity band is 17,140 cents
    (360 x 45 x 1.15 x 0.92 = 17,139.6, half up).
    """
    require_non_negative("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(
        weight_grams
        * price_cents_per_kg
        * mesh_share_bp(mesh_size)
        * crumb_purity_band_bp(purity_bp),
        GRAMS_PER_KG * BP_WHOLE * BP_WHOLE,
    )


def effective_crumb_price_cents_per_kg(
    price_cents_per_kg: int, mesh_size: int, purity_bp: int
) -> int:
    """Source crumb price after mesh and purity, half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(
        price_cents_per_kg * mesh_share_bp(mesh_size) * crumb_purity_band_bp(purity_bp),
        BP_WHOLE * BP_WHOLE,
    )


def steel_purity_band_bp(purity_bp: int) -> int:
    """Share of source steel price wire earns at its purity."""
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9500:
        return BP_WHOLE
    if purity_bp >= 9000:
        return 9000
    return 7500


def steel_value_cents(weight_grams: int, price_cents_per_kg: int, purity_bp: int) -> int:
    """Steel wire value at source price and purity band."""
    require_non_negative("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(
        weight_grams * price_cents_per_kg * steel_purity_band_bp(purity_bp),
        GRAMS_PER_KG * BP_WHOLE,
    )


def dry_fluff_grams(weight_grams: int, moisture_bp: int) -> int:
    """Dry grams in a textile fluff lot, rounded half up once."""
    require_non_negative("weight_grams", weight_grams)
    require_percent_bp("moisture_bp", moisture_bp)
    return div_half_up(weight_grams * (BP_WHOLE - moisture_bp), BP_WHOLE)


def fluff_value_cents(weight_grams: int, price_cents_per_kg: int, moisture_bp: int) -> int:
    """Fluff value on its dry grams at the source fluff price."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return grams_value_cents(dry_fluff_grams(weight_grams, moisture_bp), price_cents_per_kg)
