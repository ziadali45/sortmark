"""Timber operations: lots, contamination checks, chipping.

Every operation checks and writes in one transaction, with
audit rows from the record engine, so stock, status and price
can never drift apart. Pure rules live in
:mod:`sortmark.timber`; reports live in
:mod:`sortmark.timber_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber import (
    chip_loss_bp,
    chip_yield_bp,
    contamination_bp_from_sample,
    dry_weight_g,
    grade_band_allowed,
    lot_purchase_cents,
    lot_verdict,
    moisture_bp_from_sample,
    mulch_yield_bp,
    net_weight_g,
    require_bp,
    timber_grade_band,
    validate_chip_balance,
)
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

check_facility = require_at_facility


def receive_timber_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    supplier: str,
    received_on: str,
    gross_g: int,
    tare_g: int = 0,
    moisture_bp: int = 0,
    contamination_bp: int = 0,
    paint_bp: int = 0,
    treatment_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound lot and judge it against its source.

    Net and dry weights are derived exactly from gross, tare
    and moisture, and the source must be active at this
    facility. A lot past a source limit, or in a grade band
    the source does not tolerate, is rejected in the same
    transaction that records it, so a rejected lot is
    evidence, not a rumour; a marginal lot is accepted but
    named as marginal, with its purchase value corrected to
    the source target moisture.
    """
    require_date("received_on", received_on)
    net_g = net_weight_g(gross_g, tare_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("contamination_bp", contamination_bp)
    grade_band = timber_grade_band(paint_bp, treatment_bp)
    with store.transaction():
        source = get_record(store, registry, "timber-source", source_id)
        check_facility(source, facility_id, "source")
        if str(source["status"]) != "active":
            raise ConflictError(f"source {source['code']} is {source['status']}")
        verdict = lot_verdict(
            moisture_bp,
            contamination_bp,
            row_int(source, "moisture_limit_bp"),
            row_int(source, "contamination_limit_bp"),
        )
        if not grade_band_allowed(grade_band, str(source["max_grade_band"])):
            verdict = "rejected"
        lot = create_record(
            store,
            registry,
            "timber-lot",
            {
                "code": code,
                "facility_id": facility_id,
                "source_id": source_id,
                "supplier": supplier,
                "received_on": received_on,
                "gross_g": gross_g,
                "tare_g": tare_g,
                "net_g": net_g,
                "dry_g": dry_weight_g(net_g, moisture_bp),
                "moisture_bp": moisture_bp,
                "contamination_bp": contamination_bp,
                "paint_bp": paint_bp,
                "treatment_bp": treatment_bp,
                "grade_band": grade_band,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        lot = transition_record(
            store, registry, "timber-lot", row_int(lot, "id"), outcome, actor=actor
        )
    return {
        "lot": lot,
        "verdict": verdict,
        "grade_band": grade_band,
        "purchase_cents": lot_purchase_cents(
            net_g,
            moisture_bp,
            row_int(source, "target_moisture_bp"),
            row_int(source, "base_price_cents_per_tonne"),
        ),
    }
