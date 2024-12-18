"""Scrap metals operations: lots, separation, shearing, bales.

Checks and writes share one transaction so a lot cannot be
separated before it is accepted, a separation run cannot
recover more than went in, and a bale cannot be booked at a
density no buyer would take. Weights are integer kilograms,
shares integer basis points and money integer cents, priced
per kilogram with moisture and contamination deducted and
rounded half-up exactly once. Reports live in
:mod:`sortmark.metals_reports`.
"""

from __future__ import annotations

from sortmark.domain_metals import METAL_GRADES, METAL_TYPES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

CONTAMINATION_REJECT_BP = 800
CONTAMINATION_QUARANTINE_BP = 300
MOISTURE_QUARANTINE_BP = 1500
BASE_PRICE_CENTS_PER_KG = {
    "steel": 18,
    "cast_iron": 15,
    "aluminium": 145,
    "copper": 620,
    "brass": 380,
    "stainless": 110,
    "zinc": 160,
    "lead": 150,
    "mixed": 25,
}
GRADE_MULTIPLIER_BP = {
    "heavy_melt": 11000,
    "shredded": 10000,
    "busheling": 11500,
    "ubc": 9000,
    "extrusion": 12000,
    "wire": 12500,
    "mixed": 8000,
}


def ferrous_split_kg(kg: int, ferrous_bp: int) -> tuple[int, int]:
    """Ferrous and non-ferrous kilograms in a lot, half-up once.

    The ferrous share rounds half-up and the non-ferrous rest
    is what remains, so the two parts always sum to the lot.
    """
    require_non_negative("kg", kg)
    _require_bp("ferrous_bp", ferrous_bp)
    ferrous = div_half_up(kg * ferrous_bp, 10000)
    return ferrous, kg - ferrous


def deduction_bp(moisture_bp: int, contamination_bp: int) -> int:
    """Combined moisture and contamination deduction in bp."""
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    total = moisture_bp + contamination_bp
    if total > 10000:
        raise ValidationError("moisture_bp and contamination_bp exceed the whole lot")
    return total


def payable_kg(kg: int, moisture_bp: int, contamination_bp: int) -> int:
    """Kilograms paid for after moisture/contamination deduction."""
    require_non_negative("kg", kg)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    return div_half_up(kg * kept_bp, 10000)


def lot_value_cents(
    kg: int, price_cents_per_kg: int, moisture_bp: int, contamination_bp: int
) -> int:
    """Lot value at a per-kilogram price, deduction applied once.

    The kept share and the price multiply the gross weight in
    one expression, so the cent total rounds half-up a single
    time rather than through a rounded payable weight.
    """
    require_non_negative("kg", kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    return div_half_up(kg * price_cents_per_kg * kept_bp, 10000)


def grade_price_cents_per_kg(metal_type: str, grade: str) -> int:
    """Indicative grade price: base metal price times grade band."""
    require_choice("metal_type", metal_type, METAL_TYPES)
    require_choice("grade", grade, METAL_GRADES)
    base = BASE_PRICE_CENTS_PER_KG[metal_type]
    return div_half_up(base * GRADE_MULTIPLIER_BP[grade], 10000)


def metal_value_cents(
    kg: int,
    metal_type: str,
    grade: str,
    moisture_bp: int,
    contamination_bp: int,
) -> int:
    """Grade-priced metal value in cents, rounded half-up once.

    Base price, grade multiplier and kept share all enter one
    numerator; pricing through a rounded per-kilogram figure
    first would round twice and drift on heavy lots.
    """
    require_non_negative("kg", kg)
    require_choice("metal_type", metal_type, METAL_TYPES)
    require_choice("grade", grade, METAL_GRADES)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    base = BASE_PRICE_CENTS_PER_KG[metal_type]
    multiplier = GRADE_MULTIPLIER_BP[grade]
    return div_half_up(kg * base * multiplier * kept_bp, 100_000_000)


def lot_verdict(moisture_bp: int, contamination_bp: int) -> str:
    """Gate verdict for an incoming scrap lot.

    Dirt, plastic and rubber past eight percent is rejected
    outright; lesser contamination or a rain-soaked load is
    quarantined for picking and drying; the rest is accepted
    straight to the separation line.
    """
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    if contamination_bp > CONTAMINATION_REJECT_BP:
        return "reject"
    if contamination_bp > CONTAMINATION_QUARANTINE_BP:
        return "quarantine"
    if moisture_bp > MOISTURE_QUARANTINE_BP:
        return "quarantine"
    return "accept"


def grade_eligible(
    moisture_bp: int,
    contamination_bp: int,
    max_moisture_bp: int,
    max_contamination_bp: int,
) -> bool:
    """True when a lot sits inside a grade's moisture/dirt caps."""
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("max_moisture_bp", max_moisture_bp)
    _require_bp("max_contamination_bp", max_contamination_bp)
    return moisture_bp <= max_moisture_bp and contamination_bp <= max_contamination_bp


def blend_ferrous_bp(parts: tuple[tuple[int, int], ...]) -> int:
    """Ferrous share of a blend of (kg, ferrous_bp) parts, half-up."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_kg = 0
    weighted = 0
    for kg, ferrous_bp in parts:
        require_non_negative("kg", kg)
        _require_bp("ferrous_bp", ferrous_bp)
        total_kg += kg
        weighted += kg * ferrous_bp
    require_positive("total_kg", total_kg)
    return div_half_up(weighted, total_kg)


def ferrous_share_bp(ferrous_kg: int, total_kg: int) -> int:
    """Ferrous share of a separated total in basis points."""
    require_non_negative("ferrous_kg", ferrous_kg)
    require_non_negative("total_kg", total_kg)
    return ratio_bp(ferrous_kg, total_kg)
