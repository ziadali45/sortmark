"""Safety inspection, drill and training entity specs.

Split from :mod:`sortmark.domain_safety`, which re-exports
these names. Facilities, equipment and users are
referenced, never duplicated.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
)
from sortmark.specs import EntitySpec

INSPECTION_TYPES = ("routine", "pre_shift", "monthly", "annual", "post_incident")

SAFETY_INSPECTION_SPEC = EntitySpec(
    name="safety-inspection",
    table="safety_inspections",
    fields=(
        code_field(),
        facility_ref(),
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
        facility_ref(),
        choice_field("drill_type", DRILL_TYPES, default="fire"),
        date_field("scheduled_on"),
        optional_text_field("conducted_on"),
        int_field("expected_participants", minimum=0, default=0),
        int_field("participants", minimum=0, default=0),
        bp_field("compliance_bp"),
        status_field(("scheduled", "conducted", "cancelled", "overdue"), "scheduled"),
    ),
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
    transitions={
        "scheduled": ("completed", "failed"),
        "completed": ("expired",),
        "failed": ("scheduled",),
        "expired": (),
    },
)
