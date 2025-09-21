"""Carbon verification statement issuing.

Split from :mod:`sortmark.carbon_ops`, which re-exports this
name. Checks and writes share one transaction, so a
verification opinion can never be stored half-applied.
"""

from __future__ import annotations

from sortmark.carbon_rules import (
    discrepancy_bp,
    discrepancy_kg,
    materiality_threshold_kg,
    suggested_opinion,
)
from sortmark.errors import ValidationError
from sortmark.money import require_non_negative
from sortmark.records import record_in_status as _record_in_status
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
