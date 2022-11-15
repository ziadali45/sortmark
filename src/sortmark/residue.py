"""Residue disposal logic: dispatch, acceptance and diversion.

Residue is what sorting cannot recover. Each load is weighed out to
a disposal site and charged by weight: a per-tonne rate plus a fixed
gate fee, with tax in basis points on the sum. All money is integer
cents and every division rounds half-up, matching invoicing, so a
cost can be reproduced exactly from the stored inputs.

Diversion is the share of inbound weight that does not end up as
residue, expressed in basis points with exact integer division.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.loads import net_weight_kg
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@dataclass(frozen=True)
class DisposalCost:
    """Itemised disposal charge for one residue load, in cents."""

    weight_cents: int
    gate_fee_cents: int
    tax_cents: int
    total_cents: int


def _require_non_negative(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be a non-negative integer")
    return value


def weight_charge_cents(net_kg: int, rate_cents_per_tonne: int) -> int:
    """Per-tonne charge for ``net_kg``, rounded half-up to cents."""
    _require_non_negative("net_kg", net_kg)
    _require_non_negative("rate_cents_per_tonne", rate_cents_per_tonne)
    return (net_kg * rate_cents_per_tonne + 500) // 1000


def disposal_cost(
    net_kg: int,
    *,
    rate_cents_per_tonne: int,
    gate_fee_cents: int,
    tax_bp: int,
) -> DisposalCost:
    """Full charge: weight plus gate fee, then tax on the subtotal."""
    _require_non_negative("gate_fee_cents", gate_fee_cents)
    if isinstance(tax_bp, bool) or not isinstance(tax_bp, int) or not 0 <= tax_bp <= 10_000:
        raise ValidationError("tax_bp must be between 0 and 10000")
    weight = weight_charge_cents(net_kg, rate_cents_per_tonne)
    subtotal = weight + gate_fee_cents
    tax = (subtotal * tax_bp + 5_000) // 10_000
    return DisposalCost(
        weight_cents=weight,
        gate_fee_cents=gate_fee_cents,
        tax_cents=tax,
        total_cents=subtotal + tax,
    )


def disposal_cost_cents(
    net_kg: int,
    *,
    rate_cents_per_tonne: int,
    gate_fee_cents: int,
    tax_bp: int,
) -> int:
    return disposal_cost(
        net_kg,
        rate_cents_per_tonne=rate_cents_per_tonne,
        gate_fee_cents=gate_fee_cents,
        tax_bp=tax_bp,
    ).total_cents


def residue_net_kg(gross_kg: int, tare_kg: int) -> int:
    """Net residue weight; gross must exceed tare, as at the gate."""
    return net_weight_kg(gross_kg, tare_kg)


def diversion_rate_bp(diverted_kg: int, total_kg: int) -> int:
    """Diverted share of total weight in basis points, floored.

    Flooring is deliberate: a reported diversion rate never overstates
    recovery. Zero total weight reports zero rather than dividing.
    """
    _require_non_negative("diverted_kg", diverted_kg)
    _require_non_negative("total_kg", total_kg)
    if diverted_kg > total_kg:
        raise ValidationError(f"diverted_kg ({diverted_kg}) cannot exceed total_kg ({total_kg})")
    if total_kg == 0:
        return 0
    return diverted_kg * 10_000 // total_kg


def residue_share_bp(residue_kg: int, inbound_kg: int) -> int:
    """Residue share of inbound weight in basis points, floored."""
    _require_non_negative("residue_kg", residue_kg)
    _require_non_negative("inbound_kg", inbound_kg)
    if inbound_kg == 0:
        return 0
    return residue_kg * 10_000 // inbound_kg


def diversion_from_residue_bp(residue_kg: int, inbound_kg: int) -> int:
    """Diversion implied by residue against inbound, floored.

    Residue above inbound (stock drawdown, moisture loss reversed)
    clamps diversion at zero instead of reporting a negative rate.
    """
    _require_non_negative("residue_kg", residue_kg)
    _require_non_negative("inbound_kg", inbound_kg)
    if inbound_kg == 0 or residue_kg >= inbound_kg:
        return 0
    return (inbound_kg - residue_kg) * 10_000 // inbound_kg


def site_day_kg(store: Store, disposal_site_id: int, on_date: str) -> int:
    """Net kg already dispatched to a site on one date (SQL sum)."""
    total = store.scalar(
        "SELECT COALESCE(SUM(net_kg), 0) FROM residue_loads "
        "WHERE disposal_site_id = ? AND dispatched_on = ? "
        "AND status IN ('dispatched', 'accepted')",
        (disposal_site_id, on_date),
    )
    return int(str(total))


def plan_residue_load(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Create a planned load with net weight and estimated cost.

    The estimate uses the destination site's current rate, gate fee
    and tax, so a plan can be priced before the truck leaves.
    """
    site = get_record(store, registry, "disposal-site", int(str(values["disposal_site_id"])))
    net = residue_net_kg(int(str(values.get("gross_kg", 0))), int(str(values.get("tare_kg", 0))))
    prepared = dict(values)
    prepared["net_kg"] = net
    prepared["cost_cents"] = disposal_cost_cents(
        net,
        rate_cents_per_tonne=int(str(site["rate_cents_per_tonne"])),
        gate_fee_cents=int(str(site["gate_fee_cents"])),
        tax_bp=int(str(site["tax_bp"])),
    )
    return create_record(store, registry, "residue-load", prepared, actor=actor)


def dispatch_residue_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned load, enforcing site status and capacity.

    A suspended or closed site takes nothing. When the site declares
    a daily capacity, the day's dispatched plus accepted weight plus
    this load must fit inside it; zero capacity means undeclared.
    """
    load = get_record(store, registry, "residue-load", load_id)
    site = get_record(store, registry, "disposal-site", int(str(load["disposal_site_id"])))
    if site["status"] != "active":
        raise ConflictError(
            f"disposal site {site['code']} is {site['status']}, cannot accept dispatch"
        )
    capacity = int(str(site["capacity_kg_per_day"]))
    if capacity > 0:
        used = site_day_kg(store, int(str(site["id"])), str(load["dispatched_on"]))
        if used + int(str(load["net_kg"])) > capacity:
            raise ConflictError(
                f"disposal site {site['code']} daily capacity {capacity} kg "
                f"would be exceeded ({used} kg already dispatched)"
            )
    return transition_record(store, registry, "residue-load", load_id, "dispatched", actor=actor)


def accept_residue_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    accepted_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a dispatched load accepted at the site on a date."""
    load = get_record(store, registry, "residue-load", load_id)
    if accepted_on < str(load["dispatched_on"]):
        raise ValidationError(
            f"accepted_on ({accepted_on}) is before dispatched_on ({load['dispatched_on']})"
        )
    transition_record(store, registry, "residue-load", load_id, "accepted", actor=actor)
    return update_record(
        store, registry, "residue-load", load_id, {"accepted_on": accepted_on}, actor=actor
    )


def reject_residue_load(
    store: Store,
    registry: SpecRegistry,
    load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a dispatched load rejected at the gate; it can re-plan."""
    return transition_record(store, registry, "residue-load", load_id, "rejected", actor=actor)
