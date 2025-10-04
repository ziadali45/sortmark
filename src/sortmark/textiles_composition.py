"""Textile fibre composition and contamination rules.

Split from :mod:`sortmark.textiles`, which re-exports
these names. Weights are integer kilograms and shares
integer basis points; every division rounds half up
exactly once through the shared money helpers.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up, require_non_negative
from sortmark.validation import require_percent_bp


def composition_total_bp(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Declared fibre composition summed in basis points."""
    require_percent_bp("cotton_bp", cotton_bp)
    require_percent_bp("polyester_bp", polyester_bp)
    require_percent_bp("wool_bp", wool_bp)
    require_percent_bp("other_bp", other_bp)
    return cotton_bp + polyester_bp + wool_bp + other_bp


def require_composition(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Refuse a composition that does not sum to the whole lot.

    The four shares describe every kilogram received, so a
    total short of or past 10000 basis points means fibre was
    lost or double-counted at the gate and the lot cannot be
    priced or sorted against a blend that does not exist.
    """
    total = composition_total_bp(cotton_bp, polyester_bp, wool_bp, other_bp)
    if total != BP_WHOLE:
        raise ValidationError(f"fibre composition must sum to 10000 bp, got {total}")
    return total


def dominant_fibre(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> str:
    """Largest declared fibre; ties resolve in declaration order."""
    require_composition(cotton_bp, polyester_bp, wool_bp, other_bp)
    shares = (
        ("cotton", cotton_bp),
        ("polyester", polyester_bp),
        ("wool", wool_bp),
        ("other", other_bp),
    )
    return max(shares, key=lambda item: item[1])[0]


def fibre_kg(net_kg: int, share_bp: int) -> int:
    """Kilograms of one fibre in a net lot, rounded half up."""
    require_non_negative("net_kg", net_kg)
    require_percent_bp("share_bp", share_bp)
    return div_half_up(net_kg * share_bp, BP_WHOLE)


def net_kg_after_contamination(gross_kg: int, contamination_bp: int) -> int:
    """Sortable kilograms once contamination is taken out.

    Rounding is half up, once, at the lot: 1,001 kg at 333 bp
    contamination leaves 968 kg, not a floored 967.
    """
    require_non_negative("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    return div_half_up(gross_kg * (BP_WHOLE - contamination_bp), BP_WHOLE)


def contamination_kg(gross_kg: int, contamination_bp: int) -> int:
    """Kilograms rejected as contamination from a gross lot."""
    require_non_negative("gross_kg", gross_kg)
    return gross_kg - net_kg_after_contamination(gross_kg, contamination_bp)


def over_contamination_limit(contamination_bp: int, limit_bp: int) -> bool:
    """Whether contamination passes a source limit; at limit passes."""
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    return contamination_bp > limit_bp
