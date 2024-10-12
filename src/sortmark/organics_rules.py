"""Pure organics rules: moisture, C:N, maturity, biogas maths.

No store access lives here; every function takes plain integers
(kilograms, basis points, tenths of a degree, cents) and either
returns an exact integer or verdict, or raises
:class:`sortmark.errors.ValidationError`. The transactional
operations in :mod:`sortmark.organics` call these rules inside
their write transaction.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, require_non_negative, require_positive
from sortmark.validation import require_percent_bp as _require_bp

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
