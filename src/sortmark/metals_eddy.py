"""Eddy-current separation for scrap metals.

Split from :mod:`sortmark.metals`, which re-exports these
names. Checks and writes share one transaction so a lot
cannot be separated before it is accepted and a run cannot
recover more than went in.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.metals_grading import recovery_verdict, separation_loss_kg
from sortmark.money import ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def separation_recovery_bp(recovered_kg: int, available_kg: int) -> int:
    """Recovered share of the metal available to a separator."""
    require_non_negative("recovered_kg", recovered_kg)
    require_non_negative("available_kg", available_kg)
    return ratio_bp(recovered_kg, available_kg)


def record_eddy_run(
    store: Store,
    registry: SpecRegistry,
    lot_id: int,
    *,
    code: str,
    run_on: str,
    operator: str,
    input_kg: int,
    recovered_kg: int,
    residue_kg: int,
    reject_kg: int = 0,
    rotor_hz: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Run the non-ferrous fraction over the eddy separator.

    The lot must already be separated (or accepted, for a
    purely non-ferrous lot); the run marks it processed in
    the same transaction that records the recovery.
    """
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    loss = separation_loss_kg(input_kg, recovered_kg, residue_kg, reject_kg)
    with store.transaction():
        lot = get_record(store, registry, "metal-lot", lot_id)
        if str(lot["status"]) not in ("accepted", "separated"):
            raise ConflictError(f"metal lot {lot['code']} is {lot['status']}")
        if input_kg > row_int(lot, "gross_kg"):
            raise ValidationError("input_kg exceeds the lot gross_kg")
        run = create_record(
            store,
            registry,
            "eddy-current-run",
            {
                "code": code,
                "metal_lot_id": lot_id,
                "run_on": run_on,
                "operator": operator,
                "input_kg": input_kg,
                "recovered_kg": recovered_kg,
                "residue_kg": residue_kg,
                "reject_kg": reject_kg,
                "rotor_hz": rotor_hz,
            },
            actor=actor,
        )
        updated = transition_record(store, registry, "metal-lot", lot_id, "processed", actor=actor)
    recovery = separation_recovery_bp(recovered_kg, input_kg)
    return {
        "run": run,
        "lot": updated,
        "recovery_bp": recovery,
        "recovery_verdict": recovery_verdict(recovery),
        "residue_bp": ratio_bp(residue_kg, input_kg),
        "loss_kg": loss,
    }
