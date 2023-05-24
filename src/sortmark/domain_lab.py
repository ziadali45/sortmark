"""Output quality lab entity specs: limits, samples, tests, claims.

A spec limit is the contractual ceiling (or floor) for one measured
parameter of one material, optionally tightened for a single buyer,
with a tolerance band inside which a result is marginal rather than
failed. A lab sample is the physical portion cut from a bale or a
shipment and followed through chain of custody from collection to
disposal. Lab tests queue against a sample, test results snapshot
the measured value against the limit they were judged by, and a
quality certificate summarises the verified results behind one
shipment. Buyer claims price a delivered shortfall in exact cents,
claim evidence carries the proof behind the decision, and
calibration checks record whether the instruments that produced the
results were reading true. Bales, shipments, materials, facilities,
parties and equipment are referenced, never duplicated.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    kg_field,
    optional_ref_field,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

LAB_PARAMETERS = (
    "contamination",
    "moisture",
    "ash",
    "fines",
    "pvc",
    "metal",
    "prohibitives",
    "outthrows",
    "yield",
)

LAB_UNITS = ("bp", "ppm")

SPEC_LIMIT_SPEC = EntitySpec(
    name="spec-limit",
    table="spec_limits",
    fields=(
        code_field(),
        ref_field("material_id", "material"),
        optional_ref_field("party_id", "party"),
        choice_field("parameter", LAB_PARAMETERS),
        choice_field("unit", LAB_UNITS, default="bp"),
        choice_field("direction", ("max", "min"), default="max"),
        int_field("limit_value", minimum=0, default=0),
        int_field("tolerance_value", minimum=0, default=0),
        date_field("effective_from"),
        optional_text_field("effective_to"),
        status_field(("draft", "active", "superseded", "expired"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "superseded"),
        "active": ("superseded", "expired"),
        "superseded": (),
        "expired": (),
    },
    order_by="effective_from, id",
)

SAMPLE_KINDS = ("bale_core", "grab", "composite", "retained", "buyer_split")

SAMPLE_STATUSES = (
    "collected",
    "sealed",
    "in_transit",
    "received",
    "in_analysis",
    "reported",
    "retained",
    "disposed",
    "rejected",
    "lost",
)

LAB_SAMPLE_SPEC = EntitySpec(
    name="lab-sample",
    table="lab_samples",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        optional_ref_field("bale_id", "bale"),
        optional_ref_field("shipment_id", "shipment"),
        choice_field("sample_kind", SAMPLE_KINDS, default="grab"),
        date_field("taken_on"),
        text_field("taken_by"),
        int_field("weight_grams", minimum=0, default=0),
        optional_text_field("seal_ref"),
        optional_text_field("received_on"),
        optional_text_field("reported_on"),
        status_field(SAMPLE_STATUSES, "collected"),
    ),
    status_field="status",
    transitions={
        "collected": ("sealed", "rejected", "lost"),
        "sealed": ("in_transit", "received", "lost"),
        "in_transit": ("received", "lost"),
        "received": ("in_analysis", "rejected"),
        "in_analysis": ("reported", "rejected"),
        "reported": ("retained", "disposed"),
        "retained": ("disposed",),
        "disposed": (),
        "rejected": ("disposed",),
        "lost": (),
    },
    order_by="taken_on, id",
)

TEST_METHODS = (
    "gravimetric",
    "nir",
    "titration",
    "visual_sort",
    "moisture_oven",
    "xrf",
    "sieve",
)

LAB_TEST_SPEC = EntitySpec(
    name="lab-test",
    table="lab_tests",
    fields=(
        code_field(),
        ref_field("sample_id", "lab-sample"),
        optional_ref_field("spec_limit_id", "spec-limit"),
        choice_field("parameter", LAB_PARAMETERS),
        choice_field("method", TEST_METHODS, default="gravimetric"),
        optional_text_field("analyst"),
        optional_text_field("started_on"),
        optional_text_field("completed_on"),
        status_field(("queued", "running", "completed", "failed", "cancelled"), "queued"),
    ),
    status_field="status",
    transitions={
        "queued": ("running", "cancelled"),
        "running": ("completed", "failed", "cancelled"),
        "completed": (),
        "failed": ("queued",),
        "cancelled": (),
    },
)

VERDICTS = ("pass", "marginal", "fail")

TEST_RESULT_SPEC = EntitySpec(
    name="test-result",
    table="test_results",
    fields=(
        code_field(),
        ref_field("test_id", "lab-test"),
        ref_field("sample_id", "lab-sample"),
        choice_field("parameter", LAB_PARAMETERS),
        choice_field("unit", LAB_UNITS, default="bp"),
        int_field("measured_value", minimum=0, default=0),
        int_field("limit_value", minimum=0, default=0),
        int_field("deviation_value", default=0),
        int_field("deviation_bp", default=0),
        choice_field("verdict", VERDICTS, default="pass"),
        date_field("recorded_on"),
        recorded_status_field(),
    ),
    status_field="status",
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="recorded_on, id",
)

QUALITY_CERTIFICATE_SPEC = EntitySpec(
    name="quality-certificate",
    table="quality_certificates",
    fields=(
        code_field(),
        ref_field("shipment_id", "shipment"),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        optional_ref_field("party_id", "party"),
        optional_ref_field("sample_id", "lab-sample"),
        optional_text_field("issued_on"),
        optional_text_field("expires_on"),
        int_field("result_count", minimum=0, default=0),
        int_field("pass_count", minimum=0, default=0),
        int_field("marginal_count", minimum=0, default=0),
        int_field("fail_count", minimum=0, default=0),
        int_field("worst_deviation_bp", default=0),
        status_field(("draft", "issued", "revoked", "expired"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("issued", "revoked"),
        "issued": ("revoked", "expired"),
        "revoked": (),
        "expired": (),
    },
    order_by="issued_on, id",
)

CALIBRATION_CHECK_SPEC = EntitySpec(
    name="calibration-check",
    table="calibration_checks",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("equipment_id", "equipment"),
        text_field("instrument_name"),
        choice_field("parameter", LAB_PARAMETERS),
        choice_field("unit", LAB_UNITS, default="bp"),
        int_field("reference_value", minimum=0, default=0),
        int_field("measured_value", minimum=0, default=0),
        int_field("deviation_value", default=0),
        int_field("tolerance_value", minimum=0, default=0),
        choice_field("verdict", ("pass", "fail"), default="pass"),
        date_field("checked_on"),
        optional_text_field("next_due_on"),
        recorded_status_field(),
    ),
    status_field="status",
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="checked_on, id",
)

CLAIM_KINDS = (
    "contamination",
    "moisture",
    "short_weight",
    "grade",
    "foreign_material",
)

CLAIM_STATUSES = (
    "open",
    "under_review",
    "evidence_requested",
    "accepted",
    "partially_accepted",
    "rejected",
    "settled",
    "withdrawn",
)

BUYER_CLAIM_SPEC = EntitySpec(
    name="buyer-claim",
    table="buyer_claims",
    fields=(
        code_field(),
        ref_field("shipment_id", "shipment"),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        optional_ref_field("certificate_id", "quality-certificate"),
        choice_field("claim_kind", CLAIM_KINDS, default="contamination"),
        date_field("claimed_on"),
        kg_field("claimed_kg", default=0),
        cents_field("price_cents_per_tonne"),
        bp_field("excess_bp"),
        bp_field("deduction_bp"),
        cents_field("claimed_cents"),
        cents_field("assessed_cents"),
        cents_field("approved_cents"),
        optional_text_field("decision"),
        optional_text_field("decided_on"),
        status_field(CLAIM_STATUSES, "open"),
    ),
    status_field="status",
    transitions={
        "open": ("under_review", "withdrawn"),
        "under_review": (
            "evidence_requested",
            "accepted",
            "partially_accepted",
            "rejected",
            "withdrawn",
        ),
        "evidence_requested": ("under_review", "rejected", "withdrawn"),
        "accepted": ("settled",),
        "partially_accepted": ("settled",),
        "rejected": (),
        "settled": (),
        "withdrawn": (),
    },
    order_by="claimed_on, id",
)

EVIDENCE_KINDS = (
    "lab_report",
    "photo",
    "weighbridge",
    "correspondence",
    "retained_sample",
    "third_party",
)

CLAIM_EVIDENCE_SPEC = EntitySpec(
    name="claim-evidence",
    table="claim_evidence",
    fields=(
        code_field(),
        ref_field("claim_id", "buyer-claim"),
        optional_ref_field("sample_id", "lab-sample"),
        optional_ref_field("result_id", "test-result"),
        choice_field("evidence_kind", EVIDENCE_KINDS, default="lab_report"),
        text_field("reference"),
        optional_text_field("received_on"),
        status_field(("pending", "received", "verified", "rejected"), "pending"),
    ),
    status_field="status",
    transitions={
        "pending": ("received", "rejected"),
        "received": ("verified", "rejected"),
        "verified": (),
        "rejected": (),
    },
)

LAB_SPECS = (
    SPEC_LIMIT_SPEC,
    LAB_SAMPLE_SPEC,
    LAB_TEST_SPEC,
    TEST_RESULT_SPEC,
    QUALITY_CERTIFICATE_SPEC,
    CALIBRATION_CHECK_SPEC,
    BUYER_CLAIM_SPEC,
    CLAIM_EVIDENCE_SPEC,
)


def register_lab(registry: SpecRegistry) -> None:
    for spec in LAB_SPECS:
        registry.register(spec)
