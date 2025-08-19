"""Carbon reduction targets: setting and closing."""

from __future__ import annotations

from sortmark.carbon_rules import (
    reduction_achieved_bp,
    target_kg_from_reduction,
    target_progress_bp,
    target_standing,
)
from sortmark.errors import ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, row_int
from sortmark.records import record_in_status as _record_in_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
