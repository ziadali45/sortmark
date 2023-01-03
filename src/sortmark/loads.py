"""Inbound load logic: weighbridge net weight and acceptance.

A load is accepted when its contamination is at or below the
material's reject threshold; above it, the load is rejected and the
reason is recorded in the audit detail. Net weight is always
gross minus tare and must be positive.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def net_weight_kg(gross_kg: int, tare_kg: int) -> int:
    if gross_kg <= tare_kg:
        raise ValidationError(f"gross_kg ({gross_kg}) must exceed tare_kg ({tare_kg})")
    return gross_kg - tare_kg


def acceptance_decision(contamination_bp: int, reject_bp: int) -> str:
    return "rejected" if contamination_bp > reject_bp else "accepted"


def receive_load(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    gross = int(str(values.get("gross_kg", 0)))
    tare = int(str(values.get("tare_kg", 0)))
    material = get_record(store, registry, "material", int(str(values.get("material_id", 0))))
    decision = acceptance_decision(
        int(str(values.get("contamination_bp", 0))),
        int(str(material["reject_contamination_bp"])),
    )
    prepared = dict(values)
    prepared["net_kg"] = net_weight_kg(gross, tare)
    prepared["status"] = decision
    # One insert in one transaction with its audit row: the decision
    # is made before the write, so no orphan received load can remain.
    return create_record(store, registry, "load", prepared, actor=actor)


def process_load(
    store: Store, registry: SpecRegistry, load_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "load", load_id, "processed", actor=actor)
