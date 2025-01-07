"""Pure residual rules: pricing, diversion, cells, credits.

No store access lives here. Weights are integer kilograms,
money integer cents and shares integer basis points; every
rounding goes through the money helpers exactly once.
Transactional operations live in :mod:`sortmark.residual`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    bp_share_cents,
    kg_value_cents,
    ratio_bp,
    require_non_negative,
    require_positive,
)

CONTAMINATION_SURCHARGE_CAP_BP = 5000


def _require_bp(name: str, value: int) -> int:
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def diversion_rate_bp(diverted_kg: int, inbound_kg: int) -> int:
    """Share of inbound weight diverted from landfill, in bp.

    Floored through :func:`ratio_bp`, so a reported diversion
    rate never overstates performance; no inbound weight reports
    zero rather than dividing.
    """
    require_non_negative("diverted_kg", diverted_kg)
    require_non_negative("inbound_kg", inbound_kg)
    if inbound_kg and diverted_kg > inbound_kg:
        raise ValidationError("diverted_kg cannot exceed inbound_kg")
    return ratio_bp(diverted_kg, inbound_kg)


def residual_rate_bp(diverted_kg: int, inbound_kg: int) -> int:
    """Share of inbound weight still landfilled, in bp."""
    if inbound_kg == 0:
        require_non_negative("diverted_kg", diverted_kg)
        return 0
    return 10000 - diversion_rate_bp(diverted_kg, inbound_kg)


def tonne_charge_cents(net_kg: int, cents_per_tonne: int) -> int:
    """Charge for a weight at a per-tonne rate, rounded half up."""
    return kg_value_cents(net_kg, cents_per_tonne)


def landfill_tax_cents(net_kg: int, tax_cents_per_tonne: int) -> int:
    """Landfill tax on a load at the contractor tax rate."""
    return kg_value_cents(net_kg, tax_cents_per_tonne)


def all_in_rate_cents_per_tonne(
    gate_fee_cents_per_tonne: int,
    haul_cents_per_tonne: int,
    tax_cents_per_tonne: int,
) -> int:
    """Gate fee plus haul plus tax, the full per-tonne cost."""
    require_non_negative("gate_fee_cents_per_tonne", gate_fee_cents_per_tonne)
    require_non_negative("haul_cents_per_tonne", haul_cents_per_tonne)
    require_non_negative("tax_cents_per_tonne", tax_cents_per_tonne)
    return gate_fee_cents_per_tonne + haul_cents_per_tonne + tax_cents_per_tonne


def contamination_excess_bp(contamination_bp: int, limit_bp: int) -> int:
    """Contamination past the stream limit, in bp, never negative."""
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("limit_bp", limit_bp)
    return max(contamination_bp - limit_bp, 0)


def contamination_surcharge_cents(
    net_kg: int,
    contamination_bp: int,
    limit_bp: int,
    gate_fee_cents_per_tonne: int,
) -> int:
    """Surcharge for contamination past the stream limit.

    The excess share of the load is charged again at the gate
    fee: excess basis points of the load gate fee, capped at
    half the gate fee so a dirty load is expensive, not absurd.
    Within the limit the surcharge is exactly zero.
    """
    excess = contamination_excess_bp(contamination_bp, limit_bp)
    gate_fee = tonne_charge_cents(net_kg, gate_fee_cents_per_tonne)
    return bp_share_cents(gate_fee, min(excess, CONTAMINATION_SURCHARGE_CAP_BP))


def price_disposal_load(
    net_kg: int,
    contamination_bp: int,
    limit_bp: int,
    gate_fee_cents_per_tonne: int,
    haul_cents_per_tonne: int,
    tax_cents_per_tonne: int,
) -> dict[str, int]:
    """Price one disposal load into its exact cent components.

    Gate fee, haul and landfill tax each round half up once at
    load level; the contamination surcharge rounds once on the
    gate fee. The total is the sum of the rounded components, so
    it always reconciles with the stored breakdown.
    """
    require_positive("net_kg", net_kg)
    gate_fee = tonne_charge_cents(net_kg, gate_fee_cents_per_tonne)
    haul = tonne_charge_cents(net_kg, haul_cents_per_tonne)
    tax = landfill_tax_cents(net_kg, tax_cents_per_tonne)
    surcharge = contamination_surcharge_cents(
        net_kg, contamination_bp, limit_bp, gate_fee_cents_per_tonne
    )
    return {
        "gate_fee_cents": gate_fee,
        "haul_cents": haul,
        "tax_cents": tax,
        "surcharge_cents": surcharge,
        "total_cents": gate_fee + haul + tax + surcharge,
    }


def cell_remaining_kg(capacity_kg: int, filled_kg: int) -> int:
    """Permitted cell capacity still unfilled, in kilograms."""
    require_positive("capacity_kg", capacity_kg)
    require_non_negative("filled_kg", filled_kg)
    if filled_kg > capacity_kg:
        raise ValidationError("filled_kg cannot exceed capacity_kg")
    return capacity_kg - filled_kg


def cell_fill_bp(capacity_kg: int, filled_kg: int) -> int:
    """Filled share of a landfill cell in basis points, floored."""
    cell_remaining_kg(capacity_kg, filled_kg)
    return ratio_bp(filled_kg, capacity_kg)


def cell_standing(capacity_kg: int, filled_kg: int) -> str:
    """Cell standing: empty, filling, near_full or full."""
    fill = cell_fill_bp(capacity_kg, filled_kg)
    if filled_kg == 0:
        return "empty"
    if filled_kg == capacity_kg:
        return "full"
    if fill >= 9000:
        return "near_full"
    return "filling"


def cell_days_to_full(capacity_kg: int, filled_kg: int, daily_kg: int) -> int:
    """Whole days until a cell fills at a daily rate, floored."""
    require_positive("daily_kg", daily_kg)
    return cell_remaining_kg(capacity_kg, filled_kg) // daily_kg
