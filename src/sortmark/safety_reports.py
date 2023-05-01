"""Safety completion operations and compliance reports.

Inspection and drill scores are basis points through
:mod:`sortmark.money`, floored so a reported score never overstates
performance. Completing an inspection below the pass threshold
raises a hazard in the same transaction: a failed inspection that
files no follow-up is just paperwork. PPE totals are exact integer
cents (quantity times unit cost). Aggregate figures are computed in
SQL; the only Python arithmetic is the exact basis-point and
average divisions, so every reported figure reproduces from the
stored rows.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, ratio_bp, require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

INSPECTION_PASS_BP = 8000
INSPECTION_CRITICAL_BP = 5000


def inspection_score_bp(items_passed: int, items_total: int) -> int:
    """Passed share of inspected items in bp, floored."""
    require_non_negative("items_passed", items_passed)
    if isinstance(items_total, bool) or not isinstance(items_total, int) or items_total <= 0:
        raise ValidationError("items_total must be a positive integer")
    if items_passed > items_total:
        raise ValidationError("items_passed must not exceed items_total")
    return ratio_bp(items_passed, items_total)


def drill_compliance_bp(participants: int, expected_participants: int) -> int:
    """Turnout share in bp, floored and capped at 10000.

    Extra attendees beyond the expected roster are welcome on the
    day but do not inflate compliance past 100%.
    """
    require_non_negative("participants", participants)
    require_non_negative("expected_participants", expected_participants)
    return min(ratio_bp(participants, expected_participants), BP_WHOLE)


def complete_inspection(
    store: Store,
    registry: SpecRegistry,
    inspection_id: int,
    *,
    completed_on: str,
    items_total: int,
    items_passed: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an in-progress inspection and score it exactly.

    Below the 80% pass threshold a hazard is raised against the
    facility (and equipment, when named) in the same transaction,
    severity major below 50% and minor otherwise, so the follow-up
    exists before the inspection can be filed away.
    """
    require_date("completed_on", completed_on)
    score_bp = inspection_score_bp(items_passed, items_total)
    inspection = get_record(store, registry, "safety-inspection", inspection_id)
    if completed_on < str(inspection["scheduled_on"]):
        raise ValidationError("completed_on must not be before scheduled_on")
    with store.transaction():
        update_record(
            store,
            registry,
            "safety-inspection",
            inspection_id,
            {
                "completed_on": completed_on,
                "items_total": items_total,
                "items_passed": items_passed,
                "score_bp": score_bp,
            },
            actor=actor,
        )
        completed = transition_record(
            store, registry, "safety-inspection", inspection_id, "completed", actor=actor
        )
        hazard: dict[str, object] | None = None
        if score_bp < INSPECTION_PASS_BP:
            hazard_values: dict[str, object] = {
                "code": f"{inspection['code']}-HZ",
                "facility_id": row_int(inspection, "facility_id"),
                "title": f"Inspection {inspection['code']} scored {score_bp} bp",
                "category": "other",
                "severity": "major" if score_bp < INSPECTION_CRITICAL_BP else "minor",
                "identified_on": completed_on,
            }
            if inspection["equipment_id"] is not None:
                hazard_values["equipment_id"] = row_int(inspection, "equipment_id")
            hazard = create_record(store, registry, "hazard", hazard_values, actor=actor)
        return {
            "inspection": completed,
            "score_bp": score_bp,
            "passed": score_bp >= INSPECTION_PASS_BP,
            "hazard": hazard,
        }
