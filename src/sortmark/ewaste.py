"""E-waste dismantling rules: yields, pricing, hazard bands.

Weights are integer grams, shares integer basis points and
money integer cents. Every priced figure multiplies its exact
inputs in one numerator and rounds half-up once through the
shared money helpers, so a stored total can always be
reproduced from the grams, share and rate that produced it.
Operations live in :mod:`sortmark.ewaste_ops`; reports in
:mod:`sortmark.ewaste_reports`.
"""

from __future__ import annotations

from sortmark.domain_ewaste import (
    BATTERY_CHEMISTRIES,
    BOARD_GRADES,
    CABLE_TYPES,
    DESTRUCTION_METHODS,
    DEVICE_CATEGORIES,
    HAZARD_CLASSES,
    HAZARDOUS_KINDS,
)
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

# Share of an intake's gross grams expected back as saleable
# recovered material, by device category. Servers and desktops
# are mostly steel and boards; printers and appliances carry
# more plastic and glass that leaves as residue.
CATEGORY_RECOVERY_BP = {
    "computer": 7800,
    "laptop": 7200,
    "phone": 6500,
    "tablet": 6600,
    "monitor": 5800,
    "printer": 5200,
    "server": 8400,
    "appliance": 7000,
    "mixed": 6500,
}
# Indicative value of recovered material, cents per kilogram of
# expected recovered grams, used to value an intake at the gate.
CATEGORY_VALUE_CENTS_PER_KG = {
    "computer": 95,
    "laptop": 140,
    "phone": 420,
    "tablet": 260,
    "monitor": 45,
    "printer": 35,
    "server": 180,
    "appliance": 55,
    "mixed": 80,
}
HAZARDOUS_REJECT_BP = 2500
HAZARDOUS_QUARANTINE_BP = 1000
CONTAMINATION_QUARANTINE_BP = 1500


def expected_recovered_grams(gross_grams: int, category: str) -> int:
    """Grams an intake should yield, category share rounded once."""
    require_non_negative("gross_grams", gross_grams)
    require_choice("category", category, DEVICE_CATEGORIES)
    return div_half_up(gross_grams * CATEGORY_RECOVERY_BP[category], 10000)


def intake_value_cents(gross_grams: int, category: str) -> int:
    """Gate value of an intake's expected recovery, in cents.

    Gross grams, the category recovery share and the per-kilo
    value enter one numerator over grams-per-kilo times basis
    points, so the cent total rounds half-up a single time.
    """
    require_non_negative("gross_grams", gross_grams)
    require_choice("category", category, DEVICE_CATEGORIES)
    numerator = gross_grams * CATEGORY_RECOVERY_BP[category]
    numerator *= CATEGORY_VALUE_CENTS_PER_KG[category]
    return div_half_up(numerator, 10_000_000)


def intake_verdict(hazardous_bp: int, contamination_bp: int) -> str:
    """Gate verdict for an incoming device intake.

    A quarter hazardous by weight is refused outright; a tenth
    hazardous, or heavy contamination, is quarantined for
    depollution before dismantling; the rest is accepted.
    """
    _require_bp("hazardous_bp", hazardous_bp)
    _require_bp("contamination_bp", contamination_bp)
    if hazardous_bp > HAZARDOUS_REJECT_BP:
        return "reject"
    if hazardous_bp > HAZARDOUS_QUARANTINE_BP:
        return "quarantine"
    if contamination_bp > CONTAMINATION_QUARANTINE_BP:
        return "quarantine"
    return "accept"


def recovery_yield_bp(recovered_grams: int, input_grams: int) -> int:
    """Recovered share of dismantled input in basis points."""
    require_non_negative("recovered_grams", recovered_grams)
    require_non_negative("input_grams", input_grams)
    return ratio_bp(recovered_grams, input_grams)


def yield_verdict(yield_bp: int, category: str) -> str:
    """Batch yield against its category expectation.

    Within five points of expectation is on target; five or
    more points above is excellent, five or more below is
    short and worth a look at what left as residue.
    """
    require_non_negative("yield_bp", yield_bp)
    require_choice("category", category, DEVICE_CATEGORIES)
    expected = CATEGORY_RECOVERY_BP[category]
    if yield_bp >= expected + 500:
        return "excellent"
    if yield_bp >= expected - 500:
        return "on_target"
    return "short"


def dismantle_loss_grams(input_grams: int, *output_grams: int) -> int:
    """Unaccounted grams in a batch; outputs may not exceed input."""
    require_non_negative("input_grams", input_grams)
    total = 0
    for grams in output_grams:
        require_non_negative("output_grams", grams)
        total += grams
    if total > input_grams:
        raise ValidationError("dismantle outputs exceed input_grams")
    return input_grams - total


def grams_per_unit(grams: int, units: int) -> int:
    """Mean grams per device, rounded half-up; units must exist."""
    require_non_negative("grams", grams)
    require_positive("units", units)
    return div_half_up(grams, units)


# Circuit-board value by grade, cents per kilogram. Server and
# telecom boards carry the gold and palladium; peripheral boards
# are mostly fibreglass with a little copper.
BOARD_PRICE_CENTS_PER_KG = {
    "server": 1450,
    "telecom": 1180,
    "motherboard": 520,
    "peripheral": 140,
    "mixed": 380,
}
COPPER_PRICE_CENTS_PER_KG = 620
ALUMINIUM_PRICE_CENTS_PER_KG = 145


def board_price_cents_per_kg(grade: str) -> int:
    """Indicative board price for a grade, cents per kilogram."""
    require_choice("grade", grade, BOARD_GRADES)
    return BOARD_PRICE_CENTS_PER_KG[grade]


def board_value_cents(grams: int, grade: str, contamination_bp: int) -> int:
    """Board lot value less contamination, rounded half-up once.

    Grams, the grade price and the kept share enter one
    numerator over grams-per-kilo times basis points; pricing
    through a rounded kilogram figure first would drift.
    """
    require_non_negative("grams", grams)
    require_choice("grade", grade, BOARD_GRADES)
    _require_bp("contamination_bp", contamination_bp)
    kept_bp = 10000 - contamination_bp
    numerator = grams * BOARD_PRICE_CENTS_PER_KG[grade] * kept_bp
    return div_half_up(numerator, 10_000_000)


def board_value_at_price_cents(
    grams: int, price_cents_per_kg: int, contamination_bp: int
) -> int:
    """Board lot value at an agreed price, contamination deducted."""
    require_non_negative("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    _require_bp("contamination_bp", contamination_bp)
    kept_bp = 10000 - contamination_bp
    return div_half_up(grams * price_cents_per_kg * kept_bp, 10_000_000)


def copper_grams(grams: int, copper_bp: int) -> int:
    """Copper grams inside a cable lot, share rounded half-up."""
    require_non_negative("grams", grams)
    _require_bp("copper_bp", copper_bp)
    return div_half_up(grams * copper_bp, 10000)


def cable_value_cents(grams: int, cable_type: str, copper_bp: int, insulation_bp: int) -> int:
    """Cable lot value from its metal content, in cents.

    Copper cable is paid on copper grams at the copper price;
    aluminium on the non-insulation grams at the aluminium
    price; mixed cable on copper grams only, since the rest is
    unproven; fibre has no metal value. Insulation and copper
    shares may not together exceed the whole lot.
    """
    require_non_negative("grams", grams)
    require_choice("cable_type", cable_type, CABLE_TYPES)
    _require_bp("copper_bp", copper_bp)
    _require_bp("insulation_bp", insulation_bp)
    if copper_bp + insulation_bp > 10000:
        raise ValidationError("copper_bp and insulation_bp exceed the whole lot")
    if cable_type == "fibre":
        return 0
    if cable_type == "aluminium":
        metal_bp = 10000 - insulation_bp
        numerator = grams * metal_bp * ALUMINIUM_PRICE_CENTS_PER_KG
        return div_half_up(numerator, 10_000_000)
    numerator = grams * copper_bp * COPPER_PRICE_CENTS_PER_KG
    return div_half_up(numerator, 10_000_000)


def cable_price_cents_per_kg(cable_type: str, copper_bp: int, insulation_bp: int) -> int:
    """Effective cents per kilogram of cable lot, half-up.

    Derived from a notional hundred kilograms through the same
    value rule, so the quoted rate and a booked total agree.
    """
    value = cable_value_cents(100_000, cable_type, copper_bp, insulation_bp)
    return div_half_up(value, 100)


# Base hazard score by chemistry. Lithium cells can run away
# thermally, cadmium and lead are toxic, alkaline is inert.
CHEMISTRY_RISK = {
    "lithium_ion": 50,
    "lithium_polymer": 55,
    "nickel_cadmium": 45,
    "nickel_metal_hydride": 25,
    "lead_acid": 40,
    "alkaline": 5,
    "mixed": 35,
}
# Disposal fee by hazard class, cents per kilogram.
HAZARD_DISPOSAL_CENTS_PER_KG = {
    "low": 60,
    "moderate": 140,
    "high": 320,
    "critical": 750,
}
# Hazardous component disposal rates, cents per kilogram.
HAZARDOUS_DISPOSAL_CENTS_PER_KG = {
    "mercury_lamp": 480,
    "crt": 210,
    "capacitor": 360,
    "toner": 120,
    "refrigerant": 900,
    "lead_glass": 260,
    "other": 180,
}


def damaged_share_bp(damaged_units: int, units: int) -> int:
    """Damaged share of a battery lot in basis points."""
    require_non_negative("damaged_units", damaged_units)
    require_non_negative("units", units)
    if damaged_units > units:
        raise ValidationError("damaged_units exceeds units")
    return ratio_bp(damaged_units, units)


def battery_risk_score(
    chemistry: str, damaged_units: int, units: int, state_of_charge_bp: int
) -> int:
    """Hazard score 0..100+ from chemistry, damage and charge.

    The chemistry base is lifted by up to forty points for the
    damaged share and twenty for a fully charged lot, each
    share scaled exactly before the total is taken.
    """
    require_choice("chemistry", chemistry, BATTERY_CHEMISTRIES)
    _require_bp("state_of_charge_bp", state_of_charge_bp)
    damage_points = div_half_up(damaged_share_bp(damaged_units, units) * 40, 10000)
    charge_points = div_half_up(state_of_charge_bp * 20, 10000)
    return CHEMISTRY_RISK[chemistry] + damage_points + charge_points


def battery_hazard_class(
    chemistry: str, damaged_units: int, units: int, state_of_charge_bp: int
) -> str:
    """Hazard band for a battery lot from its risk score.

    Under thirty is low, thirty to fifty-nine moderate, sixty
    to eighty-nine high, and ninety or more critical: those
    lots are quarantined and shipped as dangerous goods.
    """
    score = battery_risk_score(chemistry, damaged_units, units, state_of_charge_bp)
    if score >= 90:
        return "critical"
    if score >= 60:
        return "high"
    if score >= 30:
        return "moderate"
    return "low"


def battery_disposal_fee_cents(grams: int, hazard_class: str) -> int:
    """Disposal fee for a battery lot at its hazard band rate."""
    require_non_negative("grams", grams)
    require_choice("hazard_class", hazard_class, HAZARD_CLASSES)
    rate = HAZARD_DISPOSAL_CENTS_PER_KG[hazard_class]
    return div_half_up(grams * rate, 1000)


def hazardous_disposal_cents(grams: int, kind: str) -> int:
    """Disposal cost of a hazardous component lot, in cents."""
    require_non_negative("grams", grams)
    require_choice("kind", kind, HAZARDOUS_KINDS)
    rate = HAZARDOUS_DISPOSAL_CENTS_PER_KG[kind]
    return div_half_up(grams * rate, 1000)


def hazardous_rate_cents_per_kg(kind: str) -> int:
    """Indicative disposal rate for a hazardous kind."""
    require_choice("kind", kind, HAZARDOUS_KINDS)
    return HAZARDOUS_DISPOSAL_CENTS_PER_KG[kind]


# Data destruction fee by method, cents per unit. Shredding is
# the auditable default; a verified wipe is slower per drive.
DESTRUCTION_FEE_CENTS_PER_UNIT = {
    "shred": 450,
    "degauss": 380,
    "wipe": 650,
    "crush": 300,
}


def destruction_discount_bp(units: int) -> int:
    """Volume discount on destruction fees, in basis points.

    A hundred units earns five percent off, five hundred ten
    percent and a thousand fifteen; below a hundred the list
    fee stands.
    """
    require_non_negative("units", units)
    if units >= 1000:
        return 1500
    if units >= 500:
        return 1000
    if units >= 100:
        return 500
    return 0


def destruction_fee_cents(units: int, method: str) -> int:
    """Total destruction fee after the volume discount, exact.

    Units, the per-unit fee and the kept share after discount
    enter one numerator, rounded half-up a single time.
    """
    require_non_negative("units", units)
    require_choice("method", method, DESTRUCTION_METHODS)
    kept_bp = 10000 - destruction_discount_bp(units)
    fee = DESTRUCTION_FEE_CENTS_PER_UNIT[method]
    return div_half_up(units * fee * kept_bp, 10000)


def destruction_fee_at_rate_cents(units: int, fee_cents_per_unit: int) -> int:
    """Destruction fee at an agreed per-unit rate, discounted."""
    require_non_negative("units", units)
    require_non_negative("fee_cents_per_unit", fee_cents_per_unit)
    kept_bp = 10000 - destruction_discount_bp(units)
    return div_half_up(units * fee_cents_per_unit * kept_bp, 10000)


def shipment_handling_cents(value_cents: int, handling_bp: int) -> int:
    """Handling charge on a shipment's gross value, half-up."""
    require_non_negative("value_cents", value_cents)
    _require_bp("handling_bp", handling_bp)
    return div_half_up(value_cents * handling_bp, 10000)


def shipment_net_cents(value_cents: int, freight_cents: int, handling_bp: int) -> int:
    """Net shipment value after freight and handling, in cents.

    Freight and the handling share are deducted from gross
    value; a shipment whose costs eat the whole value nets
    negative and is refused at dispatch rather than clamped.
    """
    require_non_negative("value_cents", value_cents)
    require_non_negative("freight_cents", freight_cents)
    handling = shipment_handling_cents(value_cents, handling_bp)
    return value_cents - freight_cents - handling


def shipment_value_per_kg_cents(value_cents: int, grams: int) -> int:
    """Gross value per kilogram of a shipment, rounded half-up."""
    require_non_negative("value_cents", value_cents)
    require_positive("grams", grams)
    return div_half_up(value_cents * 1000, grams)


def blend_recovery_bp(parts: tuple[tuple[int, str], ...]) -> int:
    """Expected recovery of mixed intakes, gram-weighted by category."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_grams = 0
    weighted = 0
    for grams, category in parts:
        require_non_negative("grams", grams)
        require_choice("category", category, DEVICE_CATEGORIES)
        total_grams += grams
        weighted += grams * CATEGORY_RECOVERY_BP[category]
    require_positive("total_grams", total_grams)
    return div_half_up(weighted, total_grams)


def data_bearing_share_bp(data_bearing_units: int, units: int) -> int:
    """Data-bearing share of an intake in basis points."""
    require_non_negative("data_bearing_units", data_bearing_units)
    require_non_negative("units", units)
    if data_bearing_units > units:
        raise ValidationError("data_bearing_units exceeds units")
    return ratio_bp(data_bearing_units, units)
