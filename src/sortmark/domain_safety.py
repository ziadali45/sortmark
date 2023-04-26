"""Safety and compliance entity specs.

A safety permit authorises one class of hazardous work (hot work,
confined space, work at height and the like) at a facility, on named
equipment when the work is equipment-bound, for a named holder over
a validity window. Corrective actions hang off the existing
incident record rather than a second incident table. A risk
assessment scores likelihood against consequence on the usual
five-by-five matrix and carries the review date that keeps it
honest. Hazards, PPE issues, lockout-tagout, inspections, drills
and training records are declared below; facilities, equipment,
users, parties and incidents are referenced, never duplicated.
"""

from __future__ import annotations

from functools import partial

from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    int_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, FieldSpec
from sortmark.validation import require_int

PERMIT_TYPES = (
    "hot_work",
    "confined_space",
    "working_at_height",
    "electrical",
    "excavation",
    "lifting",
    "chemical",
    "general",
)

SAFETY_PERMIT_SPEC = EntitySpec(
    name="safety-permit",
    table="safety_permits",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("equipment_id", "equipment"),
        optional_ref_field("holder_user_id", "user"),
        optional_ref_field("party_id", "party"),
        choice_field("permit_type", PERMIT_TYPES, default="general"),
        text_field("title"),
        date_field("valid_from"),
        date_field("valid_to"),
        optional_text_field("issued_on"),
        optional_text_field("closed_on"),
        status_field(
            ("draft", "active", "suspended", "closed", "expired", "cancelled"),
            "draft",
        ),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "cancelled"),
        "active": ("suspended", "closed", "expired"),
        "suspended": ("active", "closed", "expired"),
        "closed": (),
        "expired": (),
        "cancelled": (),
    },
    order_by="valid_from, id",
)

ACTION_PRIORITIES = ("low", "medium", "high", "critical")

INCIDENT_ACTION_SPEC = EntitySpec(
    name="incident-action",
    table="incident_actions",
    fields=(
        code_field(),
        ref_field("incident_id", "incident"),
        ref_field("owner_user_id", "user"),
        text_field("title"),
        choice_field("priority", ACTION_PRIORITIES, default="medium"),
        date_field("due_on"),
        optional_text_field("completed_on"),
        status_field(
            ("open", "in_progress", "overdue", "done", "cancelled"),
            "open",
        ),
    ),
    status_field="status",
    transitions={
        "open": ("in_progress", "overdue", "done", "cancelled"),
        "in_progress": ("overdue", "done", "cancelled"),
        "overdue": ("in_progress", "done", "cancelled"),
        "done": (),
        "cancelled": (),
    },
    order_by="due_on, id",
)


def _matrix_field(name: str) -> FieldSpec:
    """One axis of the five-by-five risk matrix, 1..5."""
    return FieldSpec(
        name,
        partial(require_int, minimum=1, maximum=5),
        required=False,
        default=1,
        cli_type=int,
    )


RISK_BANDS = ("low", "medium", "high", "extreme")

RISK_ASSESSMENT_SPEC = EntitySpec(
    name="risk-assessment",
    table="risk_assessments",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("equipment_id", "equipment"),
        ref_field("assessor_user_id", "user"),
        text_field("title"),
        _matrix_field("likelihood"),
        _matrix_field("consequence"),
        int_field("risk_score", minimum=0, default=0),
        choice_field("band", RISK_BANDS, default="low"),
        date_field("assessed_on"),
        date_field("review_on"),
        status_field(("draft", "approved", "superseded", "expired"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("approved", "superseded"),
        "approved": ("superseded", "expired"),
        "superseded": (),
        "expired": (),
    },
    order_by="review_on, id",
)
