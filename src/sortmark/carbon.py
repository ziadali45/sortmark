"""Carbon accounting: activity emissions and inventories.

Checks and writes share one transaction so an activity cannot be
computed from a retired factor and an inventory cannot close on a
stale total. Emissions are integer kilograms of CO2e: activity
quantities are milli-units (litres, kilowatt-hours, tonne-km
times a thousand) and factors milli-kilograms per unit, so the
product rounds half up exactly once through the shared money
helpers. Offset, project, verification and target operations
live in :mod:`sortmark.carbon_ops` and are re-exported here;
reports live in :mod:`sortmark.carbon_reports`.
"""

from __future__ import annotations

from sortmark.carbon_ops import (
    close_carbon_target,
    issue_verification,
    purchase_offset_credit,
    record_project_saving,
    retire_offsets,
    set_carbon_target,
    void_offset_retirement,
)
from sortmark.carbon_rules import (
    MILLI,
    SCOPES,
    abatement_cost_cents_per_tonne,
    annualised_kg,
    credit_cost_cents,
    credit_standing,
    discrepancy_bp,
    discrepancy_kg,
    emissions_kg,
    factor_valid_on,
    implied_price_cents_per_tonne,
    intensity_kg_per_tonne,
    materiality_threshold_kg,
    net_emissions_kg,
    offset_balance_kg,
    offset_coverage_bp,
    project_lifetime_saving_kg,
    project_payback_months,
    reduction_achieved_bp,
    retirement_share_bp,
    saving_share_bp,
    scope_share_bp,
    scope_total_kg,
    suggested_opinion,
    target_kg_from_reduction,
    target_progress_bp,
    target_standing,
)
from sortmark.errors import ConflictError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.records import record_in_status as _record_in_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "MILLI",
    "SCOPES",
    "abatement_cost_cents_per_tonne",
    "annualised_kg",
    "close_carbon_target",
    "credit_cost_cents",
    "credit_standing",
    "discrepancy_bp",
    "discrepancy_kg",
    "emissions_kg",
    "factor_valid_on",
    "implied_price_cents_per_tonne",
    "intensity_kg_per_tonne",
    "issue_verification",
    "materiality_threshold_kg",
    "net_emissions_kg",
    "offset_balance_kg",
    "offset_coverage_bp",
    "project_lifetime_saving_kg",
    "project_payback_months",
    "purchase_offset_credit",
    "record_project_saving",
    "reduction_achieved_bp",
    "retire_offsets",
    "retirement_share_bp",
    "saving_share_bp",
    "scope_share_bp",
    "scope_total_kg",
    "set_carbon_target",
    "suggested_opinion",
    "target_kg_from_reduction",
    "target_progress_bp",
    "target_standing",
    "void_offset_retirement",
]


def record_carbon_activity(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    factor_id: int,
    activity_on: str,
    quantity_milliunits: int,
    inventory_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record measured activity and compute its emissions.

    The factor must be active and valid on the activity date,
    and a named inventory must be open at the same facility.
    Scope, category and the factor value are snapshotted onto
    the activity, so superseding the factor later never
    restates the recorded kilograms.
    """
    require_date("activity_on", activity_on)
    require_non_negative("quantity_milliunits", quantity_milliunits)
    with store.transaction():
        factor = get_record(store, registry, "emission-factor", factor_id)
        if str(factor["status"]) != "active":
            raise ConflictError(f"emission factor {factor['code']} is {factor['status']}")
        if not factor_valid_on(str(factor["valid_from"]), str(factor["valid_to"]), activity_on):
            raise ConflictError(f"emission factor {factor['code']} is not valid on {activity_on}")
        factor_facility = factor.get("facility_id")
        if isinstance(factor_facility, int) and factor_facility != facility_id:
            raise ConflictError(f"emission factor {factor['code']} is for another facility")
        if inventory_id is not None:
            inventory = get_record(store, registry, "ghg-inventory", inventory_id)
            if str(inventory["status"]) != "open":
                raise ConflictError(f"inventory {inventory['code']} is {inventory['status']}")
            if row_int(inventory, "facility_id") != facility_id:
                raise ConflictError(f"inventory {inventory['code']} is at another facility")
        factor_milli = row_int(factor, "factor_milli_kg_per_unit")
        kg = emissions_kg(quantity_milliunits, factor_milli)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "factor_id": factor_id,
            "activity_on": activity_on,
            "scope": str(factor["scope"]),
            "category": str(factor["category"]),
            "quantity_milliunits": quantity_milliunits,
            "factor_milli_kg_per_unit": factor_milli,
            "kg_co2e": kg,
        }
        if inventory_id is not None:
            values["inventory_id"] = inventory_id
        activity = create_record(store, registry, "carbon-activity", values, actor=actor)
    return {"activity": activity, "kg_co2e": kg, "scope": str(factor["scope"])}


def inventory_scope_totals(store: Store, inventory_id: int) -> dict[str, int]:
    """Recorded and verified activity kilograms by scope, in SQL."""
    rows = store.query(
        "SELECT scope, COALESCE(SUM(kg_co2e), 0) AS kg FROM carbon_activities "
        "WHERE inventory_id = ? AND status IN ('recorded', 'verified') GROUP BY scope",
        (inventory_id,),
    )
    totals = {scope: 0 for scope in SCOPES}
    for row in rows:
        totals[str(row["scope"])] = row_int(row, "kg")
    return totals


def close_ghg_inventory(
    store: Store,
    registry: SpecRegistry,
    inventory_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Close an open inventory on its aggregated scope totals.

    Totals are summed in SQL from live activities and written
    with the closing transition in one transaction, so the
    closed inventory can never disagree with its activities.
    Void activities are excluded; verified ones count.
    """
    with store.transaction():
        inventory = _record_in_status(
            store, registry, "ghg-inventory", inventory_id, ("open",), "inventory"
        )
        totals = inventory_scope_totals(store, inventory_id)
        total = scope_total_kg(totals["scope1"], totals["scope2"], totals["scope3"])
        update_record(
            store,
            registry,
            "ghg-inventory",
            inventory_id,
            {
                "scope1_kg": totals["scope1"],
                "scope2_kg": totals["scope2"],
                "scope3_kg": totals["scope3"],
                "total_kg": total,
            },
            actor=actor,
        )
        closed = transition_record(
            store, registry, "ghg-inventory", inventory_id, "closed", actor=actor
        )
    return {
        "inventory": closed,
        "scope1_kg": totals["scope1"],
        "scope2_kg": totals["scope2"],
        "scope3_kg": totals["scope3"],
        "total_kg": total,
        "scope1_share_bp": scope_share_bp(totals["scope1"], total),
        "scope2_share_bp": scope_share_bp(totals["scope2"], total),
        "scope3_share_bp": scope_share_bp(totals["scope3"], total),
        "annualised_kg": annualised_kg(total, row_int(inventory, "period_days")),
    }
