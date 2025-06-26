"""RDF and aggregates entity specs: feedstock to targets.

Residual streams arrive as feedstock, are shredded and
screened in batches, and leave as RDF bales for fuel,
graded aggregate lots and fines for disposal; bales are
proved by calorific tests, shipped to kilns and counted
against production targets. Weights are integer grams,
shares integer basis points and money integer cents.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    optional_party_ref,
    optional_ref_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

FEEDSTOCK_CATEGORIES = (
    "mixed_msw",
    "commercial",
    "paper_reject",
    "plastic_reject",
    "wood",
    "textile",
    "mixed",
)
FEEDSTOCK_STATUSES = (
    "received",
    "accepted",
    "quarantined",
    "rejected",
    "processed",
    "closed",
)

RDF_FEEDSTOCK_SPEC = EntitySpec(
    name="rdf-feedstock",
    table="rdf_feedstocks",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        choice_field("category", FEEDSTOCK_CATEGORIES, default="mixed"),
        date_field("received_on"),
        int_field("gross_grams", minimum=0, default=0),
        bp_field("moisture_bp"),
        bp_field("chlorine_bp"),
        bp_field("inert_bp"),
        int_field("expected_rdf_grams", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(FEEDSTOCK_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "quarantined", "rejected"),
        "accepted": ("quarantined", "processed", "closed"),
        "quarantined": ("accepted", "rejected"),
        "rejected": (),
        "processed": ("closed",),
        "closed": (),
    },
    order_by="received_on, id",
)

BATCH_STATUSES = ("planned", "in_progress", "completed", "cancelled")

RDF_BATCH_SPEC = EntitySpec(
    name="rdf-batch",
    table="rdf_batches",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("rdf_feedstock_id", "rdf-feedstock"),
        text_field("label"),
        date_field("started_on"),
        text_field("operator"),
        int_field("input_grams", minimum=0, default=0),
        int_field("rdf_grams", minimum=0, default=0),
        int_field("aggregate_grams", minimum=0, default=0),
        int_field("fines_grams", minimum=0, default=0),
        int_field("reject_grams", minimum=0, default=0),
        status_field(BATCH_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("in_progress", "completed", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="started_on, id",
)

BALE_GRADES = ("premium", "standard", "low", "mixed")
LOT_STATUSES = ("stored", "reserved", "shipped", "rejected")
LOT_TRANSITIONS = {
    "stored": ("reserved", "rejected"),
    "reserved": ("shipped", "stored"),
    "shipped": (),
    "rejected": (),
}

RDF_BALE_SPEC = EntitySpec(
    name="rdf-bale",
    table="rdf_bales",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("rdf_batch_id", "rdf-batch"),
        text_field("label"),
        choice_field("grade", BALE_GRADES, default="standard"),
        int_field("grams", minimum=0, default=0),
        int_field("volume_litres", minimum=0, default=0),
        int_field("calorific_kj_per_kg", minimum=0, default=0),
        bp_field("moisture_bp"),
        bp_field("chlorine_bp"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(LOT_STATUSES, "stored"),
    ),
    transitions=dict(LOT_TRANSITIONS),
    order_by="id",
)
