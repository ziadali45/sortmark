"""Buyer settlements from delivered shipments.

A settlement prices the delivered kilograms of one material for one
party over a period at an index-adjusted price, then subtracts
deductions (contamination, moisture, transport and the like) and
the volume rebate the party has earned. Gross, deductions, rebate
and net are all integer cents; the rebate rate comes from tiers on
total kilograms, so a bigger period earns a bigger percentage back.
Net can never go below zero by construction: deductions plus rebate
above gross is an error the caller must resolve, not a negative
settlement quietly written to the ledger.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.pricing import adjusted_price_cents_per_tonne, bp_share_cents, price_for_kg
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


@dataclass(frozen=True)
class RebateTier:
    """Rebate rate earned once total kilograms reach the threshold."""

    threshold_kg: int
    rate_bp: int


DEFAULT_REBATE_TIERS: tuple[RebateTier, ...] = (
    RebateTier(threshold_kg=0, rate_bp=0),
    RebateTier(threshold_kg=50_000, rate_bp=100),
    RebateTier(threshold_kg=100_000, rate_bp=200),
    RebateTier(threshold_kg=250_000, rate_bp=350),
)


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


def delivered_kg(
    store: Store, *, party_id: int, material_id: int, period_start: str, period_end: str
) -> tuple[int, int]:
    """Delivered kilograms and shipment count for a period, in SQL."""
    require_date("period_start", period_start)
    require_date("period_end", period_end)
    if period_end < period_start:
        raise ValidationError("period_end cannot precede period_start")
    row = store.query_one(
        "SELECT COALESCE(SUM(total_kg), 0) AS kg, COUNT(*) AS shipments "
        "FROM shipments WHERE party_id = ? AND material_id = ? "
        "AND status = 'delivered' AND shipped_on >= ? AND shipped_on <= ?",
        (party_id, material_id, period_start, period_end),
    )
    if row is None:  # aggregate without GROUP BY always returns a row
        raise ConflictError("delivered shipment aggregate returned no row")
    return int(str(row["kg"])), int(str(row["shipments"]))


def next_tier_gap_kg(
    total_kg: int, tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS
) -> int | None:
    """Kilograms still needed for the next rebate tier, if any."""
    for tier in validate_tiers(tiers):
        if total_kg < tier.threshold_kg:
            return tier.threshold_kg - total_kg
    return None


def build_settlement(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    party_id: int,
    material_id: int,
    period_start: str,
    period_end: str,
    base_cents_per_tonne: int,
    movement_bp: int = 0,
    cap_bp: int | None = None,
    floor_bp: int | None = None,
    deduction_rate_bp: int = 0,
    deduction_flat_cents: int = 0,
    tiers: tuple[RebateTier, ...] = DEFAULT_REBATE_TIERS,
    actor: str = "cli",
) -> dict[str, object]:
    """Create a calculated settlement from delivered shipments.

    Only shipments already marked delivered inside the period count;
    draft or dispatched loads are not yet the buyer's to pay for.
    The record is created through the record engine, so it is
    validated, reference-checked and audited like any other record,
    then moved draft -> calculated by the caller when ready.
    """
    kg, shipments = delivered_kg(
        store,
        party_id=party_id,
        material_id=material_id,
        period_start=period_start,
        period_end=period_end,
    )
    if shipments == 0 or kg == 0:
        raise ConflictError(
            f"no delivered shipments for party {party_id} material {material_id} "
            f"between {period_start} and {period_end}"
        )
    price = adjusted_price_cents_per_tonne(
        base_cents_per_tonne, movement_bp, cap_bp=cap_bp, floor_bp=floor_bp
    )
    gross = price_for_kg(kg, price)
    deductions = deduction_cents(gross, rate_bp=deduction_rate_bp, flat_cents=deduction_flat_cents)
    totals = settlement_totals(
        [ShipmentLine(kg=kg, cents_per_tonne=price)],
        deductions_cents=deductions,
        tiers=tiers,
    )
    record = create_record(
        store,
        registry,
        "settlement",
        {
            "code": code,
            "party_id": party_id,
            "material_id": material_id,
            "period_start": period_start,
            "period_end": period_end,
            "total_kg": totals.total_kg,
            "gross_cents": totals.gross_cents,
            "deductions_cents": totals.deductions_cents,
            "rebate_cents": totals.rebate_cents,
            "net_cents": totals.net_cents,
        },
        actor=actor,
    )
    record["price_cents_per_tonne"] = price
    record["rebate_rate_bp"] = totals.rebate_rate_bp
    record["shipment_count"] = shipments
    return record
