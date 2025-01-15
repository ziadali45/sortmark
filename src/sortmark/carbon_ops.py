"""Carbon operations: offsets, projects, verification, targets.

Split from :mod:`sortmark.carbon`, which keeps activity
recording and inventory closing and re-exports these
operations, so existing importers are unchanged. Checks and
writes share one transaction, as in the activity path, so a
credit balance, project saving, verification opinion or
target outcome can never be stored half-applied.
"""

from __future__ import annotations

from sortmark.carbon_rules import (
    abatement_cost_cents_per_tonne,
    credit_cost_cents,
    credit_standing,
    discrepancy_bp,
    discrepancy_kg,
    materiality_threshold_kg,
    offset_balance_kg,
    project_payback_months,
    reduction_achieved_bp,
    retirement_share_bp,
    saving_share_bp,
    suggested_opinion,
    target_kg_from_reduction,
    target_progress_bp,
    target_standing,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "close_carbon_target",
    "issue_verification",
    "purchase_offset_credit",
    "record_project_saving",
    "retire_offsets",
    "set_carbon_target",
    "void_offset_retirement",
]


def _record_in_status(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    allowed: tuple[str, ...],
    noun: str,
) -> dict[str, object]:
    """Fetch a record, refusing when its status forbids the operation."""
    record = get_record(store, registry, entity, record_id)
    if str(record["status"]) not in allowed:
        raise ConflictError(f"{noun} {record['code']} is {record['status']}")
    return record


def _restate_credit(
    store: Store,
    registry: SpecRegistry,
    credit: dict[str, object],
    retired_kg: int,
    *,
    actor: str,
) -> dict[str, object]:
    """Store a credit's retired total and move its standing to match.

    Expired and cancelled credits keep their standing; only
    their arithmetic is restated.
    """
    credit_id = row_int(credit, "id")
    update_record(
        store, registry, "offset-credit", credit_id, {"retired_kg": retired_kg}, actor=actor
    )
    standing = credit_standing(row_int(credit, "quantity_kg"), retired_kg)
    live = ("held", "partially_retired", "fully_retired")
    if str(credit["status"]) in live and standing != str(credit["status"]):
        return transition_record(store, registry, "offset-credit", credit_id, standing, actor=actor)
    return get_record(store, registry, "offset-credit", credit_id)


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
        credit = _record_in_status(
            store,
            registry,
            "offset-credit",
            credit_id,
            ("held", "partially_retired"),
            "offset credit",
        )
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
        credit = _restate_credit(store, registry, credit, new_retired, actor=actor)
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
        credit = _restate_credit(store, registry, credit, restored, actor=actor)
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
        project = _record_in_status(
            store, registry, "reduction-project", project_id, ("active",), "reduction project"
        )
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
        statement = _record_in_status(
            store, registry, "verification-statement", statement_id, ("draft",), "verification"
        )
        inventory_id = row_int(statement, "inventory_id")
        inventory = _record_in_status(
            store, registry, "ghg-inventory", inventory_id, ("closed",), "inventory"
        )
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
        target = _record_in_status(
            store, registry, "carbon-target", target_id, ("active",), "carbon target"
        )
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
