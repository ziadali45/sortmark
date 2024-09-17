"""Carbon accounting: activity emissions, offsets, targets, projects.

Checks and writes share one transaction so an activity cannot be
computed from a retired factor, an inventory cannot close on a
stale total, and offsets cannot be retired past the credit
balance. Emissions are integer kilograms of CO2e: activity
quantities are milli-units (litres, kilowatt-hours, tonne-km
times a thousand) and factors milli-kilograms per unit, so the
product rounds half up exactly once through the shared money
helpers. Reports live in :mod:`sortmark.carbon_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    kg_value_cents,
    ratio_bp,
    require_non_negative,
    require_positive,
    share_bp,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

SCOPES = ("scope1", "scope2", "scope3")
MILLI = 1000


def emissions_kg(quantity_milliunits: int, factor_milli_kg_per_unit: int) -> int:
    """Kilograms of CO2e from an activity quantity and its factor.

    Both inputs are milli-scaled, so the divisor is a million:
    12,500 litres of diesel (12,500,000 milli-litres) at
    2,680 milli-kg per litre is 33,500 kg exactly. Rounding is
    half up, once, at the activity line.
    """
    require_non_negative("quantity_milliunits", quantity_milliunits)
    require_non_negative("factor_milli_kg_per_unit", factor_milli_kg_per_unit)
    return div_half_up(quantity_milliunits * factor_milli_kg_per_unit, MILLI * MILLI)


def scope_total_kg(scope1_kg: int, scope2_kg: int, scope3_kg: int) -> int:
    """Gross inventory total across the three scopes."""
    require_non_negative("scope1_kg", scope1_kg)
    require_non_negative("scope2_kg", scope2_kg)
    require_non_negative("scope3_kg", scope3_kg)
    return scope1_kg + scope2_kg + scope3_kg


def scope_share_bp(scope_kg: int, total_kg: int) -> int:
    """One scope as a floored basis-point share of the gross total."""
    require_non_negative("scope_kg", scope_kg)
    require_non_negative("total_kg", total_kg)
    return share_bp(scope_kg, total_kg)


def net_emissions_kg(gross_kg: int, retired_kg: int) -> int:
    """Gross emissions less retired offsets; may go negative.

    A plant that retires more than it emitted reports a negative
    net rather than a clamped zero, so over-retirement is visible
    in the account instead of hidden by it.
    """
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("retired_kg", retired_kg)
    return gross_kg - retired_kg


def offset_coverage_bp(gross_kg: int, retired_kg: int) -> int:
    """Share of gross emissions covered by retirements, in bp."""
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("retired_kg", retired_kg)
    return ratio_bp(retired_kg, gross_kg)


def annualised_kg(period_kg: int, period_days: int) -> int:
    """A period total scaled to a 365-day year, rounded half up."""
    require_non_negative("period_kg", period_kg)
    require_positive("period_days", period_days)
    return div_half_up(period_kg * 365, period_days)


def intensity_kg_per_tonne(total_kg: int, output_kg: int) -> int:
    """Kilograms of CO2e per tonne of output, rounded half up."""
    require_non_negative("total_kg", total_kg)
    require_positive("output_kg", output_kg)
    return div_half_up(total_kg * MILLI, output_kg)


def factor_valid_on(valid_from: str, valid_to: str, on_date: str) -> bool:
    """Whether a factor's validity window covers a date.

    An empty ``valid_to`` is open-ended. Both bounds are
    inclusive: a factor valid to 31 December still prices
    activity on that day.
    """
    require_date("valid_from", valid_from)
    require_date("on_date", on_date)
    if on_date < valid_from:
        return False
    if valid_to:
        require_date("valid_to", valid_to)
        return on_date <= valid_to
    return True


def offset_balance_kg(quantity_kg: int, retired_kg: int) -> int:
    """Unretired balance of an offset credit."""
    require_non_negative("quantity_kg", quantity_kg)
    require_non_negative("retired_kg", retired_kg)
    if retired_kg > quantity_kg:
        raise ValidationError("retired_kg cannot exceed quantity_kg")
    return quantity_kg - retired_kg


def retirement_share_bp(quantity_kg: int, retired_kg: int) -> int:
    """Retired share of a credit in basis points, floored."""
    require_positive("quantity_kg", quantity_kg)
    require_non_negative("retired_kg", retired_kg)
    if retired_kg > quantity_kg:
        raise ValidationError("retired_kg cannot exceed quantity_kg")
    return ratio_bp(retired_kg, quantity_kg)


def credit_cost_cents(quantity_kg: int, price_cents_per_tonne: int) -> int:
    """Purchase cost of a credit quantity at a per-tonne price."""
    return kg_value_cents(quantity_kg, price_cents_per_tonne)


def implied_price_cents_per_tonne(total_cost_cents: int, quantity_kg: int) -> int:
    """Per-tonne price implied by a total cost, rounded half up."""
    require_non_negative("total_cost_cents", total_cost_cents)
    require_positive("quantity_kg", quantity_kg)
    return div_half_up(total_cost_cents * MILLI, quantity_kg)


def credit_standing(quantity_kg: int, retired_kg: int) -> str:
    """Credit standing from its balance: held, partial or spent."""
    balance = offset_balance_kg(quantity_kg, retired_kg)
    if retired_kg == 0:
        return "held"
    if balance == 0:
        return "fully_retired"
    return "partially_retired"


def target_kg_from_reduction(base_kg: int, reduction_bp: int) -> int:
    """Target kilograms after cutting ``reduction_bp`` from base.

    The remaining share rounds half up once: a 42 percent cut
    from 1,000,001 kg leaves 580,001 kg, not a floored 580,000.
    """
    require_non_negative("base_kg", base_kg)
    require_non_negative("reduction_bp", reduction_bp)
    if reduction_bp > BP_WHOLE:
        raise ValidationError("reduction_bp must be between 0 and 10000")
    return div_half_up(base_kg * (BP_WHOLE - reduction_bp), BP_WHOLE)


def reduction_achieved_bp(base_kg: int, current_kg: int) -> int:
    """Reduction from base to current in bp; negative if grown.

    Floored toward zero on the magnitude, so a reported cut
    never overstates and a reported rise never understates.
    """
    require_positive("base_kg", base_kg)
    require_non_negative("current_kg", current_kg)
    if current_kg <= base_kg:
        return ratio_bp(base_kg - current_kg, base_kg)
    return -ratio_bp(current_kg - base_kg, base_kg)


def target_progress_bp(base_kg: int, target_kg: int, current_kg: int) -> int:
    """Share of the required reduction already achieved, in bp.

    Uncapped: past the target reports above 10000, and growth
    above base reports negative, so standing is one number.
    """
    require_positive("base_kg", base_kg)
    require_non_negative("target_kg", target_kg)
    require_non_negative("current_kg", current_kg)
    if target_kg >= base_kg:
        raise ValidationError("target_kg must be below base_kg")
    required = base_kg - target_kg
    if current_kg <= base_kg:
        return ratio_bp(base_kg - current_kg, required)
    return -ratio_bp(current_kg - base_kg, required)


def target_standing(base_kg: int, target_kg: int, current_kg: int) -> str:
    """Target standing: met, on_track, behind or grown."""
    progress = target_progress_bp(base_kg, target_kg, current_kg)
    if current_kg <= target_kg:
        return "met"
    if progress < 0:
        return "grown"
    if progress >= 5000:
        return "on_track"
    return "behind"


def project_payback_months(capex_cents: int, annual_saving_cents: int) -> int:
    """Whole months for savings to repay capex, rounded up."""
    require_non_negative("capex_cents", capex_cents)
    require_positive("annual_saving_cents", annual_saving_cents)
    return -(-capex_cents * 12 // annual_saving_cents)


def project_lifetime_saving_kg(annual_saving_kg: int, lifetime_years: int) -> int:
    """Lifetime saving of a project at its annual rate."""
    require_non_negative("annual_saving_kg", annual_saving_kg)
    require_positive("lifetime_years", lifetime_years)
    return annual_saving_kg * lifetime_years


def abatement_cost_cents_per_tonne(
    capex_cents: int,
    annual_saving_cents: int,
    annual_saving_kg: int,
    lifetime_years: int,
) -> int:
    """Net cost per tonne abated over the project life.

    Capex less lifetime cash savings, over lifetime kilograms;
    a project that pays for itself reports zero, never a
    negative cost that would flatter the ranking.
    """
    require_non_negative("capex_cents", capex_cents)
    require_non_negative("annual_saving_cents", annual_saving_cents)
    require_positive("annual_saving_kg", annual_saving_kg)
    lifetime_kg = project_lifetime_saving_kg(annual_saving_kg, lifetime_years)
    net_cents = capex_cents - annual_saving_cents * lifetime_years
    if net_cents <= 0:
        return 0
    return div_half_up(net_cents * MILLI, lifetime_kg)


def saving_share_bp(realised_kg: int, expected_kg: int) -> int:
    """Realised saving as a floored bp share of expected."""
    require_non_negative("realised_kg", realised_kg)
    require_positive("expected_kg", expected_kg)
    return ratio_bp(realised_kg, expected_kg)


def materiality_threshold_kg(total_kg: int, materiality_bp: int) -> int:
    """Kilograms at the materiality share of a total, half up."""
    require_non_negative("total_kg", total_kg)
    require_non_negative("materiality_bp", materiality_bp)
    if materiality_bp > BP_WHOLE:
        raise ValidationError("materiality_bp must be between 0 and 10000")
    return div_half_up(total_kg * materiality_bp, BP_WHOLE)


def discrepancy_kg(reported_kg: int, verified_kg: int) -> int:
    """Absolute gap between reported and verified totals."""
    require_non_negative("reported_kg", reported_kg)
    require_non_negative("verified_kg", verified_kg)
    return abs(reported_kg - verified_kg)


def discrepancy_bp(reported_kg: int, verified_kg: int) -> int:
    """Discrepancy as floored bp of the reported total."""
    require_positive("reported_kg", reported_kg)
    return ratio_bp(discrepancy_kg(reported_kg, verified_kg), reported_kg)


def suggested_opinion(reported_kg: int, verified_kg: int, materiality_bp: int) -> str:
    """Opinion the numbers suggest: unqualified, qualified, adverse.

    Within materiality is unqualified; past it but within twice
    materiality is qualified; beyond that the inventory does
    not fairly state emissions and the opinion is adverse.
    """
    require_non_negative("materiality_bp", materiality_bp)
    gap_bp = discrepancy_bp(reported_kg, verified_kg)
    if gap_bp <= materiality_bp:
        return "unqualified"
    if gap_bp <= materiality_bp * 2:
        return "qualified"
    return "adverse"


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
        inventory = get_record(store, registry, "ghg-inventory", inventory_id)
        if str(inventory["status"]) != "open":
            raise ConflictError(f"inventory {inventory['code']} is {inventory['status']}")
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


def purchase_offset_credit(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    registry_name: str,
    vintage_year: int,
    quantity_kg: int,
    price_cents_per_tonne: int,
    purchased_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Buy an offset credit, pricing the whole quantity in cents.

    The total cost is computed from quantity and per-tonne
    price at purchase and stored, so later price moves never
    restate what the credit cost. An expiry before purchase is
    refused rather than stored as a dead credit.
    """
    require_date("purchased_on", purchased_on)
    require_positive("quantity_kg", quantity_kg)
    require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < purchased_on:
            raise ValidationError("expires_on must not be before purchased_on")
    total_cost = credit_cost_cents(quantity_kg, price_cents_per_tonne)
    credit = create_record(
        store,
        registry,
        "offset-credit",
        {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "registry": registry_name,
            "vintage_year": vintage_year,
            "quantity_kg": quantity_kg,
            "retired_kg": 0,
            "price_cents_per_tonne": price_cents_per_tonne,
            "total_cost_cents": total_cost,
            "purchased_on": purchased_on,
            "expires_on": expires_on,
        },
        actor=actor,
    )
    return {"credit": credit, "total_cost_cents": total_cost, "balance_kg": quantity_kg}


def retire_offsets(
    store: Store,
    registry: SpecRegistry,
    credit_id: int,
    *,
    code: str,
    retired_on: str,
    quantity_kg: int,
    beneficiary: str,
    reason: str,
    inventory_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Retire part or all of a credit against an inventory.

    Retirement, the credit's retired total and its standing
    transition land in one transaction: retiring past the
    balance, after expiry, or from a spent credit is refused
    whole and leaves no retirement row behind.
    """
    require_date("retired_on", retired_on)
    require_positive("quantity_kg", quantity_kg)
    with store.transaction():
        credit = get_record(store, registry, "offset-credit", credit_id)
        if str(credit["status"]) not in ("held", "partially_retired"):
            raise ConflictError(f"offset credit {credit['code']} is {credit['status']}")
        expires_on = str(credit["expires_on"])
        if expires_on and retired_on > expires_on:
            raise ConflictError(f"offset credit {credit['code']} expired on {expires_on}")
        held = row_int(credit, "quantity_kg")
        already = row_int(credit, "retired_kg")
        balance = offset_balance_kg(held, already)
        if quantity_kg > balance:
            raise ConflictError(
                f"offset credit {credit['code']} holds {balance} kg, cannot retire {quantity_kg}"
            )
        if inventory_id is not None:
            inventory = get_record(store, registry, "ghg-inventory", inventory_id)
            if row_int(inventory, "facility_id") != row_int(credit, "facility_id"):
                raise ConflictError(f"inventory {inventory['code']} is at another facility")
        values: dict[str, object] = {
            "code": code,
            "credit_id": credit_id,
            "retired_on": retired_on,
            "quantity_kg": quantity_kg,
            "beneficiary": beneficiary,
            "reason": reason,
        }
        if inventory_id is not None:
            values["inventory_id"] = inventory_id
        retirement = create_record(store, registry, "offset-retirement", values, actor=actor)
        new_retired = already + quantity_kg
        update_record(
            store,
            registry,
            "offset-credit",
            credit_id,
            {"retired_kg": new_retired},
            actor=actor,
        )
        standing = credit_standing(held, new_retired)
        if standing != str(credit["status"]):
            credit = transition_record(
                store, registry, "offset-credit", credit_id, standing, actor=actor
            )
        else:
            credit = get_record(store, registry, "offset-credit", credit_id)
    return {
        "retirement": retirement,
        "credit": credit,
        "retired_kg": new_retired,
        "balance_kg": held - new_retired,
        "retirement_share_bp": retirement_share_bp(held, new_retired),
        "retired_value_cents": credit_cost_cents(
            quantity_kg, row_int(credit, "price_cents_per_tonne")
        ),
    }


def void_offset_retirement(
    store: Store,
    registry: SpecRegistry,
    retirement_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a retirement, restoring the credit balance it took.

    The void, the restored retired total and the credit's
    standing transition land together, so a credit can never
    show kilograms retired by a retirement that no longer
    counts. An expired or cancelled credit keeps its standing;
    only its arithmetic is restored.
    """
    with store.transaction():
        retirement = get_record(store, registry, "offset-retirement", retirement_id)
        if str(retirement["status"]) == "void":
            raise ConflictError(f"retirement {retirement['code']} is already void")
        credit_id = row_int(retirement, "credit_id")
        credit = get_record(store, registry, "offset-credit", credit_id)
        restored = row_int(credit, "retired_kg") - row_int(retirement, "quantity_kg")
        if restored < 0:
            raise ConflictError(f"offset credit {credit['code']} balance would go negative")
        voided = transition_record(
            store, registry, "offset-retirement", retirement_id, "void", actor=actor
        )
        update_record(
            store,
            registry,
            "offset-credit",
            credit_id,
            {"retired_kg": restored},
            actor=actor,
        )
        standing = credit_standing(row_int(credit, "quantity_kg"), restored)
        if str(credit["status"]) in ("held", "partially_retired", "fully_retired"):
            if standing != str(credit["status"]):
                credit = transition_record(
                    store, registry, "offset-credit", credit_id, standing, actor=actor
                )
            else:
                credit = get_record(store, registry, "offset-credit", credit_id)
        else:
            credit = get_record(store, registry, "offset-credit", credit_id)
    return {
        "retirement": voided,
        "credit": credit,
        "retired_kg": restored,
        "balance_kg": row_int(credit, "quantity_kg") - restored,
    }


def record_project_saving(
    store: Store,
    registry: SpecRegistry,
    project_id: int,
    *,
    saving_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record realised saving against an active reduction project.

    Savings accumulate on the project; reaching the expected
    annual saving completes it in the same transaction, so a
    completed project always shows the saving that completed
    it and an active one never quietly passes its expectation.
    """
    require_positive("saving_kg", saving_kg)
    with store.transaction():
        project = get_record(store, registry, "reduction-project", project_id)
        if str(project["status"]) != "active":
            raise ConflictError(f"reduction project {project['code']} is {project['status']}")
        expected = row_int(project, "expected_annual_saving_kg")
        realised = row_int(project, "realised_saving_kg") + saving_kg
        update_record(
            store,
            registry,
            "reduction-project",
            project_id,
            {"realised_saving_kg": realised},
            actor=actor,
        )
        completed = expected > 0 and realised >= expected
        if completed:
            project = transition_record(
                store, registry, "reduction-project", project_id, "completed", actor=actor
            )
        else:
            project = get_record(store, registry, "reduction-project", project_id)
    return {
        "project": project,
        "realised_saving_kg": realised,
        "expected_annual_saving_kg": expected,
        "saving_share_bp": saving_share_bp(realised, expected) if expected else 0,
        "completed": completed,
        "payback_months": (
            project_payback_months(
                row_int(project, "capex_cents"), row_int(project, "annual_saving_cents")
            )
            if row_int(project, "annual_saving_cents")
            else 0
        ),
        "abatement_cost_cents_per_tonne": (
            abatement_cost_cents_per_tonne(
                row_int(project, "capex_cents"),
                row_int(project, "annual_saving_cents"),
                expected,
                row_int(project, "lifetime_years"),
            )
            if expected
            else 0
        ),
    }


def issue_verification(
    store: Store,
    registry: SpecRegistry,
    statement_id: int,
    *,
    verified_kg: int,
    opinion: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a verification statement against a closed inventory.

    The discrepancy against the inventory total is computed
    and stored with the opinion; an unqualified or qualified
    opinion verifies the inventory in the same transaction,
    while adverse or disclaimer leaves it merely closed, so a
    verified inventory always carries the statement that
    verified it.
    """
    require_non_negative("verified_kg", verified_kg)
    if opinion not in ("unqualified", "qualified", "adverse", "disclaimer"):
        raise ValidationError(f"unknown verification opinion {opinion}")
    with store.transaction():
        statement = get_record(store, registry, "verification-statement", statement_id)
        if str(statement["status"]) != "draft":
            raise ConflictError(f"verification {statement['code']} is {statement['status']}")
        inventory_id = row_int(statement, "inventory_id")
        inventory = get_record(store, registry, "ghg-inventory", inventory_id)
        if str(inventory["status"]) != "closed":
            raise ConflictError(f"inventory {inventory['code']} is {inventory['status']}")
        reported = row_int(inventory, "total_kg")
        gap = discrepancy_kg(reported, verified_kg)
        update_record(
            store,
            registry,
            "verification-statement",
            statement_id,
            {"verified_kg": verified_kg, "discrepancy_kg": gap, "opinion": opinion},
            actor=actor,
        )
        issued = transition_record(
            store, registry, "verification-statement", statement_id, "issued", actor=actor
        )
        inventory_status = str(inventory["status"])
        if opinion in ("unqualified", "qualified"):
            inventory = transition_record(
                store, registry, "ghg-inventory", inventory_id, "verified", actor=actor
            )
            inventory_status = str(inventory["status"])
    materiality = row_int(statement, "materiality_bp")
    return {
        "statement": issued,
        "inventory_status": inventory_status,
        "reported_kg": reported,
        "verified_kg": verified_kg,
        "discrepancy_kg": gap,
        "discrepancy_bp": discrepancy_bp(reported, verified_kg) if reported else 0,
        "materiality_threshold_kg": materiality_threshold_kg(reported, materiality),
        "suggested_opinion": (
            suggested_opinion(reported, verified_kg, materiality) if reported else opinion
        ),
    }


def set_carbon_target(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    base_year: int,
    base_kg: int,
    target_year: int,
    reduction_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Set a reduction target, deriving its kilogram ceiling.

    The ceiling is computed once from base and reduction share
    and stored, so progress is always measured against the
    number that was set, not a recomputation that could drift.
    """
    require_positive("base_kg", base_kg)
    if target_year <= base_year:
        raise ValidationError("target_year must be after base_year")
    target_kg = target_kg_from_reduction(base_kg, reduction_bp)
    target = create_record(
        store,
        registry,
        "carbon-target",
        {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "base_year": base_year,
            "base_kg": base_kg,
            "target_year": target_year,
            "reduction_bp": reduction_bp,
            "target_kg": target_kg,
            "current_kg": base_kg,
        },
        actor=actor,
    )
    return {"target": target, "target_kg": target_kg, "required_reduction_kg": base_kg - target_kg}


def close_carbon_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    current_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a target met or missed on its current emissions."""
    require_non_negative("current_kg", current_kg)
    with store.transaction():
        target = get_record(store, registry, "carbon-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"carbon target {target['code']} is {target['status']}")
        update_record(
            store, registry, "carbon-target", target_id, {"current_kg": current_kg}, actor=actor
        )
        outcome = "met" if current_kg <= row_int(target, "target_kg") else "missed"
        closed = transition_record(
            store, registry, "carbon-target", target_id, outcome, actor=actor
        )
    base_kg = row_int(target, "base_kg")
    target_kg = row_int(target, "target_kg")
    return {
        "target": closed,
        "outcome": outcome,
        "reduction_achieved_bp": reduction_achieved_bp(base_kg, current_kg),
        "progress_bp": target_progress_bp(base_kg, target_kg, current_kg),
        "standing": target_standing(base_kg, target_kg, current_kg),
    }
