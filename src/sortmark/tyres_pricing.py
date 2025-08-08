"""Tyre product pricing: steel, fluff, shipments, margins."""

from __future__ import annotations

from sortmark.money import BP_WHOLE, div_half_up, require_non_negative, require_positive
from sortmark.validation import require_percent_bp

GRAMS_PER_KG = 1000


def grams_value_cents(weight_grams: int, price_cents_per_kg: int) -> int:
    """Value of grams at a per-kilogram price, half up once."""
    require_non_negative("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(weight_grams * price_cents_per_kg, GRAMS_PER_KG)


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


def shipment_value_cents(weight_grams: int, price_cents_per_kg: int) -> int:
    """Value of a rubber shipment at its agreed price."""
    return grams_value_cents(weight_grams, price_cents_per_kg)


def price_cents_per_tonne(price_cents_per_kg: int) -> int:
    """A per-kilogram price restated per tonne, exact."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return price_cents_per_kg * 1000


def value_per_tonne_cents(total_cents: int, weight_grams: int) -> int:
    """Realised value per tonne of a lot, rounded half up."""
    require_non_negative("total_cents", total_cents)
    require_positive("weight_grams", weight_grams)
    return div_half_up(total_cents * GRAMS_PER_KG * 1000, weight_grams)


def margin_cents(sale_cents: int, cost_cents: int) -> int:
    """Sale less cost in cents; negative when a stage loses money."""
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    return sale_cents - cost_cents


def margin_bp(sale_cents: int, cost_cents: int) -> int:
    """Margin as bp of sale; zero sale reports zero.

    A losing stage reports a negative share through the
    half-up helper rather than the floored ratio, so the
    sign is never rounded away.
    """
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    if sale_cents == 0:
        return 0
    return div_half_up((sale_cents - cost_cents) * BP_WHOLE, sale_cents)
