"""Energy periodic operations.

Allocating bills, demand events, certificate retirement, carbon
posting, certificate sweeping, meter replacement and target
evaluation each run in one transaction through the declared
transitions. Reports live in :mod:`sortmark.energy_reports`,
which re-exports these operations.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.energy import (
    allocate_largest_remainder,
    certificate_remaining_kwh,
    demand_charge_cents,
    share_bp_of_weights,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_text


def approve_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a reconciled bill for payment."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "reconciled":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not reconciled")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "approved", actor=actor)


def pay_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Mark an approved bill paid; disputed bills never pay."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "approved":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not approved")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "paid", actor=actor)


@dataclass(frozen=True)
class AllocationShare:
    """One cost centre's weight in a bill allocation."""

    code: str
    cost_centre: str
    weight: int
    line_id: int | None = None


def allocate_bill(
    store: Store,
    registry: SpecRegistry,
    bill_id: int,
    shares: tuple[AllocationShare, ...],
    *,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Split a reconciled/approved bill across cost centres by
    weight (largest remainder, sums exact), created and posted in
    one transaction. Live allocations block re-allocation."""
    if not shares:
        raise ValidationError("shares must not be empty")
    centres = [require_text("cost_centre", share.cost_centre) for share in shares]
    if len(set(centres)) != len(centres):
        raise ValidationError("cost_centre values must be distinct")
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) not in ("reconciled", "approved"):
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not allocatable")
    existing = list_all_records(store, registry, "energy-allocation", filters={"bill_id": bill_id})
    if any(str(row["status"]) != "void" for row in existing):
        raise ConflictError(f"bill {bill['code']} already has allocations")
    weights = tuple(share.weight for share in shares)
    cents = allocate_largest_remainder(row_int(bill, "billed_cents"), weights)
    kwh = allocate_largest_remainder(row_int(bill, "metered_kwh"), weights)
    share_bp = share_bp_of_weights(weights)
    posted: list[dict[str, object]] = []
    with store.transaction():
        for share, centre, cent, kilo, bp in zip(
            shares, centres, cents, kwh, share_bp, strict=True
        ):
            values: dict[str, object] = {
                "code": share.code,
                "bill_id": bill_id,
                "cost_centre": centre,
                "weight": share.weight,
                "share_bp": bp,
                "allocated_kwh": kilo,
                "allocated_cents": cent,
            }
            if share.line_id is not None:
                values["line_id"] = share.line_id
            created = create_record(store, registry, "energy-allocation", values, actor=actor)
            posted.append(
                transition_record(
                    store,
                    registry,
                    "energy-allocation",
                    row_int(created, "id"),
                    "posted",
                    actor=actor,
                )
            )
    return posted


def record_demand_event(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    meter_id: int,
    occurred_on: str,
    peak_kw: int,
    duration_minutes: int = 0,
    demand_cents_per_kw: int,
    excess_demand_bp: int = 15000,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a peak demand event; ``charge_cents`` is the excess
    part only. At/below contracted capacity charges zero."""
    require_date("occurred_on", occurred_on)
    _require_non_negative("duration_minutes", duration_minutes)
    meter = get_record(store, registry, "energy-meter", meter_id)
    contracted_kw = row_int(meter, "contracted_kw")
    total, excess_kw = demand_charge_cents(
        peak_kw,
        contracted_kw=contracted_kw,
        demand_cents_per_kw=demand_cents_per_kw,
        excess_demand_bp=excess_demand_bp,
    )
    charge = total - min(peak_kw, contracted_kw) * demand_cents_per_kw
    with store.transaction():
        return create_record(
            store,
            registry,
            "demand-event",
            {
                "code": code,
                "meter_id": meter_id,
                "occurred_on": occurred_on,
                "peak_kw": peak_kw,
                "contracted_kw": contracted_kw,
                "excess_kw": excess_kw,
                "duration_minutes": duration_minutes,
                "charge_cents": charge,
            },
            actor=actor,
        )


def retire_certificate(
    store: Store,
    registry: SpecRegistry,
    certificate_id: int,
    *,
    kwh: int,
    retired_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Retire ``kwh`` of a held certificate, partly or in full;
    after expiry or beyond remaining quantity is refused."""
    require_date("retired_on", retired_on)
    if isinstance(kwh, bool) or not isinstance(kwh, int) or kwh <= 0:
        raise ValidationError("kwh must be a positive integer")
    cert = get_record(store, registry, "renewable-certificate", certificate_id)
    if str(cert["status"]) != "held":
        raise ConflictError(f"certificate {cert['code']} is {cert['status']}, not held")
    if retired_on > str(cert["expires_on"]):
        raise ConflictError(f"certificate {cert['code']} expired {cert['expires_on']}")
    remaining = certificate_remaining_kwh(
        row_int(cert, "quantity_kwh"), row_int(cert, "retired_kwh")
    )
    if kwh > remaining:
        raise ConflictError(f"certificate {cert['code']} has {remaining} kWh remaining, not {kwh}")
    retired = row_int(cert, "retired_kwh") + kwh
    with store.transaction():
        updated = update_record(
            store,
            registry,
            "renewable-certificate",
            certificate_id,
            {"retired_kwh": retired, "retired_on": retired_on},
            actor=actor,
        )
        if retired == row_int(cert, "quantity_kwh"):
            updated = transition_record(
                store, registry, "renewable-certificate", certificate_id, "retired", actor=actor
            )
    return updated
