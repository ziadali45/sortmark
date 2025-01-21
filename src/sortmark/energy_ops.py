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
    carbon_figures,
    certificate_remaining_kwh,
    demand_charge_cents,
    period_days,
    share_bp_of_weights,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up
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


def post_carbon_entry(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    period_start: str,
    period_end: str,
    energy_kwh: int,
    processed_kg: int,
    emission_factor_g_per_kwh: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Create and post a carbon entry with computed intensity."""
    period_days(period_start, period_end)
    figures = carbon_figures(
        energy_kwh=energy_kwh,
        processed_kg=processed_kg,
        emission_factor_g_per_kwh=emission_factor_g_per_kwh,
    )
    with store.transaction():
        created = create_record(
            store,
            registry,
            "carbon-entry",
            {
                "code": code,
                "facility_id": facility_id,
                "period_start": period_start,
                "period_end": period_end,
                "energy_kwh": energy_kwh,
                "processed_kg": processed_kg,
                "emission_factor_g_per_kwh": emission_factor_g_per_kwh,
                "co2_grams": figures.co2_grams,
                "intensity_g_per_tonne": figures.intensity_g_per_tonne,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "carbon-entry", row_int(created, "id"), "posted", actor=actor
        )


def sweep_expired_certificates(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Expire held certificates whose expiry has passed by ``on_date``."""
    require_date("on_date", on_date)
    held = list_all_records(store, registry, "renewable-certificate", filters={"status": "held"})
    expired = [row for row in held if str(row["expires_on"]) < on_date]
    with store.transaction():
        for row in expired:
            transition_record(
                store, registry, "renewable-certificate", row_int(row, "id"), "expired", actor=actor
            )
    return {
        "on_date": on_date,
        "expired": len(expired),
        "codes": [str(row["code"]) for row in expired],
    }


def replace_meter(
    store: Store,
    registry: SpecRegistry,
    meter_id: int,
    *,
    code: str,
    name: str,
    installed_on: str,
    serial_ref: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Retire a meter and install its replacement atomically,
    inheriting facility/utility/modulus/multiplier/contracted kW.
    A duplicate code rolls the retirement back."""
    require_date("installed_on", installed_on)
    meter = get_record(store, registry, "energy-meter", meter_id)
    if str(meter["status"]) == "retired":
        raise ConflictError(f"meter {meter['code']} is already retired")
    with store.transaction():
        transition_record(store, registry, "energy-meter", meter_id, "retired", actor=actor)
        return create_record(
            store,
            registry,
            "energy-meter",
            {
                "code": code,
                "facility_id": row_int(meter, "facility_id"),
                "utility": str(meter["utility"]),
                "name": name,
                "serial_ref": serial_ref,
                "rollover_modulus_kwh": row_int(meter, "rollover_modulus_kwh"),
                "multiplier": row_int(meter, "multiplier"),
                "contracted_kw": row_int(meter, "contracted_kw"),
                "installed_on": installed_on,
            },
            actor=actor,
        )


def evaluate_energy_target(
    store: Store, registry: SpecRegistry, target_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Evaluate a draft/active target against verified consumption
    in its period: at/under target is ``met``, above ``missed``."""
    target = get_record(store, registry, "energy-target", target_id)
    if str(target["status"]) not in ("draft", "active"):
        raise ConflictError(f"target {target['code']} is {target['status']}")
    period_days(str(target["period_start"]), str(target["period_end"]))
    row = store.query_one(
        "SELECT COALESCE(SUM(r.consumption_kwh), 0) AS actual_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' AND m.facility_id = ? AND m.utility = ? "
        "AND r.read_on >= ? AND r.read_on <= ?",
        (
            row_int(target, "facility_id"),
            str(target["utility"]),
            str(target["period_start"]),
            str(target["period_end"]),
        ),
    )
    actual = row_int(row, "actual_kwh") if row else 0
    target_kwh = row_int(target, "target_kwh")
    variance = actual - target_kwh
    variance_bp = div_half_up(variance * 10_000, target_kwh) if target_kwh else 0
    outcome = "met" if actual <= target_kwh else "missed"
    with store.transaction():
        if str(target["status"]) == "draft":
            transition_record(store, registry, "energy-target", target_id, "active", actor=actor)
        update_record(
            store,
            registry,
            "energy-target",
            target_id,
            {"actual_kwh": actual, "variance_kwh": variance, "variance_bp": variance_bp},
            actor=actor,
        )
        return transition_record(store, registry, "energy-target", target_id, outcome, actor=actor)


def void_bill_allocations(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Void a bill's live allocations so it can be re-allocated.

    Paid bills keep their allocations: the money has moved.
    """
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) == "paid":
        raise ConflictError(f"bill {bill['code']} is paid; allocations stand")
    live = [
        row
        for row in list_all_records(
            store, registry, "energy-allocation", filters={"bill_id": bill_id}
        )
        if str(row["status"]) != "void"
    ]
    if not live:
        raise ConflictError(f"bill {bill['code']} has no live allocations")
    with store.transaction():
        for row in live:
            transition_record(
                store, registry, "energy-allocation", row_int(row, "id"), "void", actor=actor
            )
    return {"bill_id": bill_id, "voided": len(live), "codes": [str(row["code"]) for row in live]}
