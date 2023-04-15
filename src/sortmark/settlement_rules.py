"""Pure settlement rules: rebate tiers, deductions and net amounts.

All amounts are integer cents; deductions plus rebate above gross
is an error, never a negative settlement.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import bp_share_cents
from sortmark.pricing import price_for_kg


@dataclass(frozen=True)
class RebateTier:
    """Rebate rate earned once total kilograms reach the threshold."""

    threshold_kg: int
    rate_bp: int


DEFAULT_REBATE_TIERS: tuple[RebateTier, ...] = (
    RebateTier(0, 0),
    RebateTier(50_000, 100),
    RebateTier(100_000, 200),
    RebateTier(250_000, 350),
)


def validate_tiers(tiers: tuple[RebateTier, ...]) -> tuple[RebateTier, ...]:
    """Tiers must ascend by threshold with no duplicate thresholds."""
    if not tiers:
        raise ValidationError("at least one rebate tier is required")
    previous = -1
    for tier in tiers:
        if tier.threshold_kg < 0:
            raise ValidationError("tier threshold_kg must be non-negative")
        if tier.rate_bp < 0 or tier.rate_bp > 10_000:
            raise ValidationError("tier rate_bp must be between 0 and 10000")
        if tier.threshold_kg <= previous:
            raise ValidationError("rebate tiers must ascend by threshold_kg")
        previous = tier.threshold_kg
    return tiers


def rebate_rate_bp(total_kg: int, tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS) -> int:
    """Highest tier rate whose threshold the kilograms have reached."""
    if total_kg < 0:
        raise ValidationError("total_kg must be non-negative")
    rate = 0
    for tier in validate_tiers(tiers):
        if total_kg >= tier.threshold_kg:
            rate = tier.rate_bp
    return rate


def rebate_cents(
    gross_cents: int,
    total_kg: int,
    tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS,
) -> int:
    return bp_share_cents(gross_cents, rebate_rate_bp(total_kg, tiers))


def next_tier_gap_kg(
    total_kg: int, tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS
) -> int | None:
    """Kilograms still needed for the next rebate tier, if any."""
    for tier in validate_tiers(tiers):
        if total_kg < tier.threshold_kg:
            return tier.threshold_kg - total_kg
    return None


def deduction_cents(gross_cents: int, *, rate_bp: int = 0, flat_cents: int = 0) -> int:
    """One deduction: a percentage of gross plus a flat amount."""
    if flat_cents < 0:
        raise ValidationError("flat_cents must be non-negative")
    return bp_share_cents(gross_cents, rate_bp) + flat_cents


def settlement_net_cents(gross_cents: int, deductions: int, rebate: int) -> int:
    if gross_cents < 0 or deductions < 0 or rebate < 0:
        raise ValidationError("settlement amounts must be non-negative")
    net = gross_cents - deductions - rebate
    if net < 0:
        raise ConflictError(
            f"deductions {deductions} and rebate {rebate} exceed gross {gross_cents}"
        )
    return net


@dataclass(frozen=True)
class ShipmentLine:
    """Delivered kilograms priced at one per-tonne price."""

    kg: int
    cents_per_tonne: int

    @property
    def gross_cents(self) -> int:
        return price_for_kg(self.kg, self.cents_per_tonne)


@dataclass(frozen=True)
class SettlementTotals:
    total_kg: int
    gross_cents: int
    deductions_cents: int
    rebate_rate_bp: int
    rebate_cents: int
    net_cents: int


def settlement_totals(
    lines: list[ShipmentLine],
    *,
    deductions_cents: int = 0,
    tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS,
) -> SettlementTotals:
    """Totals for priced shipment lines, rebate tiered on total kg."""
    if not lines:
        raise ValidationError("a settlement needs at least one shipment line")
    total_kg = sum(line.kg for line in lines)
    gross = sum(line.gross_cents for line in lines)
    rate = rebate_rate_bp(total_kg, tiers)
    rebate = bp_share_cents(gross, rate)
    net = settlement_net_cents(gross, deductions_cents, rebate)
    return SettlementTotals(
        total_kg=total_kg,
        gross_cents=gross,
        deductions_cents=deductions_cents,
        rebate_rate_bp=rate,
        rebate_cents=rebate,
        net_cents=net,
    )
