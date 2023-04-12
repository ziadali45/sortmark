"""Pure emission rules: limits, classification and rolling means.

A reading is compared with its permit limit in integer milli-units.
Bands are decided by cross-multiplication, never floats: at or below
80% of the limit is compliant, up to the limit is a warning, up to
150% is a breach, and beyond that severe.
"""

from __future__ import annotations

from collections.abc import Sequence

from sortmark.errors import ValidationError
from sortmark.money import ratio_bp

WARNING_BP = 8_000
SEVERE_BP = 15_000


def _require_reading(value_milli: int, limit_milli: int) -> None:
    if isinstance(value_milli, bool) or not isinstance(value_milli, int) or value_milli < 0:
        raise ValidationError("value_milli must be a non-negative integer")
    if isinstance(limit_milli, bool) or not isinstance(limit_milli, int) or limit_milli < 1:
        raise ValidationError("limit_milli must be a positive integer")


def utilisation_bp(value_milli: int, limit_milli: int) -> int:
    """Reading as basis points of its limit, floored; may exceed 10000."""
    _require_reading(value_milli, limit_milli)
    return ratio_bp(value_milli, limit_milli)


def exceedance_bp(value_milli: int, limit_milli: int) -> int:
    """How far above the limit a reading sits, in basis points."""
    _require_reading(value_milli, limit_milli)
    if value_milli <= limit_milli:
        return 0
    return ratio_bp(value_milli - limit_milli, limit_milli)


def classify_reading(value_milli: int, limit_milli: int) -> str:
    """Band a reading: compliant, warning, breach or severe."""
    _require_reading(value_milli, limit_milli)
    scaled = value_milli * 10_000
    if scaled <= WARNING_BP * limit_milli:
        return "compliant"
    if value_milli <= limit_milli:
        return "warning"
    if scaled <= SEVERE_BP * limit_milli:
        return "breach"
    return "severe"


def is_breach(classification: str) -> bool:
    return classification in ("breach", "severe")


def rolling_average_milli(values: Sequence[int], window: int) -> int:
    """Mean of the last ``window`` values, rounded half-up.

    Fewer values than the window averages what exists; an empty
    series or a non-positive window is a caller error.
    """
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValidationError("window must be a positive integer")
    if not values:
        raise ValidationError("values must not be empty")
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValidationError("values must be non-negative integers")
    tail = values[-window:]
    return (sum(tail) * 2 + len(tail)) // (2 * len(tail))


def rolling_average_bp(values: Sequence[int], limit_milli: int, window: int) -> int:
    """Rolling mean expressed against the limit, in basis points."""
    return utilisation_bp(rolling_average_milli(values, window), limit_milli)
