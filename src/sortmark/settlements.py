"""Buyer settlements from delivered shipments.

Delivered kilograms for one party/material/period are priced at an
index-adjusted price, less deductions and the volume rebate earned
from kilogram tiers. Rebate, deduction and net rules live in
:mod:`sortmark.settlement_rules`.
"""

from sortmark.pricing import adjusted_price_cents_per_tonne, price_for_kg
from sortmark.records import create_record
from sortmark.settlement_rules import (
    DEFAULT_REBATE_TIERS,
    RebateTier,
    ShipmentLine,
    deduction_cents,
    settlement_totals,
)
from sortmark.store import Record, Registry, Store, atomic
from sortmark.validation import ConflictError, ValidationError, require_date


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


@atomic
def build_settlement(
    store: Store,
    registry: Registry,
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
) -> Record:
    """Create a settlement from delivered shipments in the period.

    Only delivered shipments count. Creation goes through the record
    engine (validated, reference-checked, audited); the caller moves
    it draft -> calculated when ready. The delivered-kilogram read
    and the settlement write run inside one write transaction, so
    a shipment delivered concurrently cannot be half-counted.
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
        [ShipmentLine(kg=kg, cents_per_tonne=price)], deductions_cents=deductions, tiers=tiers
    )
    values: Record = {
        "code": code,
        "party_id": party_id,
        "material_id": material_id,
        "period_start": period_start,
        "period_end": period_end,
        "total_kg": totals.total_kg,
        "price_cents_per_tonne": price,
        "rebate_rate_bp": totals.rebate_rate_bp,
        "shipment_count": shipments,
        "gross_cents": totals.gross_cents,
        "deductions_cents": totals.deductions_cents,
        "rebate_cents": totals.rebate_cents,
        "net_cents": totals.net_cents,
    }
    return create_record(store, registry, "settlement", values, actor=actor)
