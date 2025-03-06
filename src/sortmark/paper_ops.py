"""Paper operations: bales, moisture tests, pulping, repulping.

Every operation checks and writes in one transaction, with
audit rows from the record engine, so stock, status and price
can never drift apart. Pure rules live in
:mod:`sortmark.paper`; reports live in
:mod:`sortmark.paper_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.paper import (
    bale_grade_band,
    bale_purchase_cents,
    bale_verdict,
    dry_weight_g,
    net_weight_g,
    require_bp,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def check_facility(row: dict[str, object], facility_id: int, kind: str) -> None:
    require_at_facility(row, facility_id, kind)


def receive_paper_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    grade_id: int,
    supplier: str,
    received_on: str,
    gross_g: int,
    tare_g: int = 0,
    moisture_bp: int = 0,
    prohibitives_bp: int = 0,
    outthrow_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive an inbound bale and judge it against its grade.

    Net and dry weights are derived exactly from gross, tare
    and moisture, and the grade must be active at this
    facility. A bale past any grade limit is rejected in the
    same transaction that records it, so a rejected bale is
    evidence, not a rumour; a marginal bale is accepted but
    named as marginal, with its purchase value corrected to
    the grade target moisture.
    """
    require_date("received_on", received_on)
    net_g = net_weight_g(gross_g, tare_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("prohibitives_bp", prohibitives_bp)
    require_bp("outthrow_bp", outthrow_bp)
    with store.transaction():
        grade = get_record(store, registry, "paper-grade", grade_id)
        check_facility(grade, facility_id, "grade")
        if str(grade["status"]) != "active":
            raise ConflictError(f"grade {grade['code']} is {grade['status']}")
        verdict = bale_verdict(
            moisture_bp,
            prohibitives_bp,
            outthrow_bp,
            row_int(grade, "moisture_limit_bp"),
            row_int(grade, "prohibitives_limit_bp"),
            row_int(grade, "outthrow_limit_bp"),
        )
        bale = create_record(
            store,
            registry,
            "paper-bale",
            {
                "code": code,
                "facility_id": facility_id,
                "grade_id": grade_id,
                "supplier": supplier,
                "received_on": received_on,
                "gross_g": gross_g,
                "tare_g": tare_g,
                "net_g": net_g,
                "dry_g": dry_weight_g(net_g, moisture_bp),
                "moisture_bp": moisture_bp,
                "prohibitives_bp": prohibitives_bp,
                "outthrow_bp": outthrow_bp,
            },
            actor=actor,
        )
        outcome = "rejected" if verdict == "rejected" else "accepted"
        bale = transition_record(
            store, registry, "paper-bale", row_int(bale, "id"), outcome, actor=actor
        )
    return {
        "bale": bale,
        "verdict": verdict,
        "grade_band": bale_grade_band(prohibitives_bp, outthrow_bp),
        "purchase_cents": bale_purchase_cents(
            net_g,
            moisture_bp,
            row_int(grade, "target_moisture_bp"),
            row_int(grade, "base_price_cents_per_tonne"),
        ),
    }
