"""E-waste battery hazard bands and disposal fees.

Split from :mod:`sortmark.ewaste`, which re-exports these
names. Shares are integer basis points and money integer
cents, rounded half-up once.
"""

from __future__ import annotations

from sortmark.domain_ewaste import BATTERY_CHEMISTRIES, HAZARD_CLASSES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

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
