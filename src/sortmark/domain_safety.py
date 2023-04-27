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
    bp_field,
    cents_field,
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
from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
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


HAZARD_CATEGORIES = (
    "mechanical",
    "electrical",
    "chemical",
    "biological",
    "ergonomic",
    "fire",
    "vehicle",
    "other",
)

HAZARD_SPEC = EntitySpec(
    name="hazard",
    table="hazards",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("equipment_id", "equipment"),
        optional_ref_field("risk_assessment_id", "risk-assessment"),
        text_field("title"),
        choice_field("category", HAZARD_CATEGORIES, default="other"),
        choice_field("severity", ("minor", "major", "critical"), default="minor"),
        date_field("identified_on"),
        status_field(("identified", "controlled", "monitoring", "closed"), "identified"),
    ),
    status_field="status",
    transitions={
        "identified": ("controlled", "closed"),
        "controlled": ("monitoring", "closed"),
        "monitoring": ("identified", "closed"),
        "closed": (),
    },
    order_by="identified_on, id",
)

PPE_ITEMS = (
    "gloves",
    "helmet",
    "hi_vis",
    "eye_protection",
    "ear_protection",
    "respirator",
    "boots",
    "coverall",
)

PPE_ISSUE_SPEC = EntitySpec(
    name="ppe-issue",
    table="ppe_issues",
    fields=(
        code_field(),
        ref_field("user_id", "user"),
        optional_ref_field("facility_id", "facility"),
        choice_field("item", PPE_ITEMS),
        int_field("quantity", minimum=1, default=1),
        cents_field("unit_cost_cents"),
        cents_field("total_cents"),
        date_field("issued_on"),
        optional_text_field("expires_on"),
        optional_text_field("returned_on"),
        status_field(("issued", "returned", "lost", "expired"), "issued"),
    ),
    status_field="status",
    transitions={
        "issued": ("returned", "lost", "expired"),
        "returned": (),
        "lost": (),
        "expired": (),
    },
    order_by="issued_on, id",
)

LOCKOUT_TAGOUT_SPEC = EntitySpec(
    name="lockout-tagout",
    table="lockout_tagouts",
    fields=(
        code_field(),
        ref_field("equipment_id", "equipment"),
        ref_field("applied_by_user_id", "user"),
        text_field("reason"),
        date_field("applied_on"),
        optional_text_field("released_on"),
        optional_text_field("released_by"),
        status_field(("applied", "released"), "applied"),
    ),
    status_field="status",
    transitions={
        "applied": ("released",),
        "released": (),
    },
    order_by="applied_on, id",
)


INSPECTION_TYPES = ("routine", "pre_shift", "monthly", "annual", "post_incident")

SAFETY_INSPECTION_SPEC = EntitySpec(
    name="safety-inspection",
    table="safety_inspections",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("equipment_id", "equipment"),
        ref_field("inspector_user_id", "user"),
        choice_field("inspection_type", INSPECTION_TYPES, default="routine"),
        date_field("scheduled_on"),
        optional_text_field("completed_on"),
        int_field("items_total", minimum=0, default=0),
        int_field("items_passed", minimum=0, default=0),
        bp_field("score_bp"),
        status_field(("scheduled", "in_progress", "completed", "cancelled"), "scheduled"),
    ),
    status_field="status",
    transitions={
        "scheduled": ("in_progress", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="scheduled_on, id",
)

DRILL_TYPES = ("fire", "evacuation", "spill", "first_aid", "confined_space")

SAFETY_DRILL_SPEC = EntitySpec(
    name="safety-drill",
    table="safety_drills",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("drill_type", DRILL_TYPES, default="fire"),
        date_field("scheduled_on"),
        optional_text_field("conducted_on"),
        int_field("expected_participants", minimum=0, default=0),
        int_field("participants", minimum=0, default=0),
        bp_field("compliance_bp"),
        status_field(("scheduled", "conducted", "cancelled", "overdue"), "scheduled"),
    ),
    status_field="status",
    transitions={
        "scheduled": ("conducted", "cancelled", "overdue"),
        "overdue": ("conducted", "cancelled"),
        "conducted": (),
        "cancelled": (),
    },
    order_by="scheduled_on, id",
)

TRAINING_COURSES = (
    "induction",
    "manual_handling",
    "fire_warden",
    "first_aid",
    "lockout_tagout",
    "confined_space",
    "forklift",
)

SAFETY_TRAINING_SPEC = EntitySpec(
    name="safety-training",
    table="safety_trainings",
    fields=(
        code_field(),
        ref_field("user_id", "user"),
        choice_field("course", TRAINING_COURSES),
        optional_text_field("completed_on"),
        optional_text_field("expires_on"),
        bp_field("score_bp"),
        status_field(("scheduled", "completed", "expired", "failed"), "scheduled"),
    ),
    status_field="status",
    transitions={
        "scheduled": ("completed", "failed"),
        "completed": ("expired",),
        "failed": ("scheduled",),
        "expired": (),
    },
)

SAFETY_SPECS = (
    SAFETY_PERMIT_SPEC,
    INCIDENT_ACTION_SPEC,
    RISK_ASSESSMENT_SPEC,
    HAZARD_SPEC,
    PPE_ISSUE_SPEC,
    LOCKOUT_TAGOUT_SPEC,
    SAFETY_INSPECTION_SPEC,
    SAFETY_DRILL_SPEC,
    SAFETY_TRAINING_SPEC,
)


def register_safety(registry: SpecRegistry) -> None:
    for spec in SAFETY_SPECS:
        registry.register(spec)
