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
from sortmark.specs import EntitySpec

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
