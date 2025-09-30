"""Glass cullet colour mix and furnace grade rules.

Split from :mod:`sortmark.glass`, which re-exports these
names. Shares are integer basis points.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, require_non_negative

DOMINANT_COLOUR_MIN_BP = 6000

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


def require_bp(name: str, value: int) -> int:
    """Validate a basis-point value for operations and reports."""
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def colour_mix_total_bp(clear_bp: int, green_bp: int, amber_bp: int, other_bp: int) -> int:
    """Sum of a lot colour mix; a whole lot totals 10000 bp."""
    require_bp("clear_bp", clear_bp)
    require_bp("green_bp", green_bp)
    require_bp("amber_bp", amber_bp)
    require_bp("other_bp", other_bp)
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
    require_bp("share_bp", share_bp)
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
