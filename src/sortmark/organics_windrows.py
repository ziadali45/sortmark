"""Windrow formation from accepted organics feedstock.

Split from :mod:`sortmark.organics`, which re-exports this
name. Checks and writes share one transaction so a windrow
cannot be formed from batches that were never accepted.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_positive
from sortmark.organics_rules import (
    blend_cn_x100,
    blend_moisture_bp,
    cn_verdict,
    moisture_verdict,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def form_windrow(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    formed_on: str,
    batch_ids: tuple[int, ...],
    length_m: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Form a windrow from accepted batches in one transaction.

    Every batch must be accepted and at the same facility; the
    windrow starts at the summed wet weight with the blend
    moisture and C:N reported, and each batch is consumed in
    the same transaction, so a refused batch leaves no
    half-formed windrow behind.
    """
    require_date("formed_on", formed_on)
    if not batch_ids:
        raise ValidationError("batch_ids must name at least one batch")
    if len(set(batch_ids)) != len(batch_ids):
        raise ValidationError("batch_ids must not repeat a batch")
    with store.transaction():
        batches = [get_record(store, registry, "feedstock-batch", bid) for bid in batch_ids]
        for batch in batches:
            if str(batch["status"]) != "accepted":
                raise ConflictError(f"feedstock batch {batch['code']} is {batch['status']}")
            require_at_facility(batch, facility_id, "feedstock batch")
        total_kg = sum(row_int(batch, "wet_kg") for batch in batches)
        require_positive("total_kg", total_kg)
        windrow = create_record(
            store,
            registry,
            "windrow",
            {
                "code": code,
                "facility_id": facility_id,
                "label": label,
                "formed_on": formed_on,
                "initial_kg": total_kg,
                "current_kg": total_kg,
                "length_m": length_m,
            },
            actor=actor,
        )
        for batch in batches:
            transition_record(
                store,
                registry,
                "feedstock-batch",
                row_int(batch, "id"),
                "consumed",
                actor=actor,
            )
        moisture = blend_moisture_bp(
            tuple((row_int(b, "wet_kg"), row_int(b, "moisture_bp")) for b in batches)
        )
        nitrogen = sum(row_int(b, "wet_kg") * row_int(b, "nitrogen_bp") for b in batches)
        ratio = (
            blend_cn_x100(
                tuple(
                    (row_int(b, "wet_kg"), row_int(b, "carbon_bp"), row_int(b, "nitrogen_bp"))
                    for b in batches
                )
            )
            if nitrogen
            else 0
        )
    return {
        "windrow": windrow,
        "batches_consumed": len(batches),
        "initial_kg": total_kg,
        "blend_moisture_bp": moisture,
        "moisture_verdict": moisture_verdict(moisture),
        "blend_cn_x100": ratio,
        "cn_verdict": cn_verdict(ratio) if ratio else "unknown",
    }
