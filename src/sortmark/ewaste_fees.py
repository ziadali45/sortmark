"""E-waste fees: destruction pricing and shipment netting."""

from __future__ import annotations

from sortmark.domain_ewaste import DESTRUCTION_METHODS
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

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


def data_bearing_share_bp(data_bearing_units: int, units: int) -> int:
    """Data-bearing share of an intake in basis points."""
    require_non_negative("data_bearing_units", data_bearing_units)
    require_non_negative("units", units)
    if data_bearing_units > units:
        raise ValidationError("data_bearing_units exceeds units")
    return ratio_bp(data_bearing_units, units)
