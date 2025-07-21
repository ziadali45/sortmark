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

AGGREGATE_TYPES = (
    "crushed_concrete",
    "brick",
    "asphalt",
    "glass_sand",
    "mixed_rubble",
    "soil",
)
AGGREGATE_GRADINGS = ("fine", "medium", "coarse", "oversize")

AGGREGATE_LOT_SPEC = EntitySpec(
    name="aggregate-lot",
    table="aggregate_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("rdf_batch_id", "rdf-batch"),
        text_field("label"),
        choice_field("aggregate_type", AGGREGATE_TYPES, default="mixed_rubble"),
        choice_field("grading", AGGREGATE_GRADINGS, default="medium"),
        int_field("grams", minimum=0, default=0),
        bp_field("fines_bp"),
        bp_field("contamination_bp"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(LOT_STATUSES, "stored"),
    ),
    transitions=dict(LOT_TRANSITIONS),
    order_by="id",
)

FINES_STATUSES = ("stored", "quarantined", "manifested", "disposed")

FINES_LOT_SPEC = EntitySpec(
    name="fines-lot",
    table="fines_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("rdf_batch_id", "rdf-batch"),
        text_field("label"),
        int_field("grams", minimum=0, default=0),
        bp_field("organic_bp"),
        bp_field("moisture_bp"),
        int_field("disposal_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(FINES_STATUSES, "stored"),
    ),
    transitions={
        "stored": ("quarantined", "manifested"),
        "quarantined": ("stored", "manifested"),
        "manifested": ("disposed",),
        "disposed": (),
    },
    order_by="id",
)

TEST_METHODS = ("bomb", "proximate", "ultimate")
TEST_STATUSES = ("draft", "issued", "revoked")

CALORIFIC_TEST_SPEC = EntitySpec(
    name="calorific-test",
    table="calorific_tests",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("rdf_bale_id", "rdf-bale"),
        text_field("label"),
        choice_field("method", TEST_METHODS, default="bomb"),
        date_field("tested_on"),
        int_field("calorific_kj_per_kg", minimum=0, default=0),
        bp_field("moisture_bp"),
        bp_field("chlorine_bp"),
        bp_field("ash_bp"),
        cents_field("fee_cents"),
        cents_field("total_cents"),
        status_field(TEST_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("issued", "revoked"),
        "issued": ("revoked",),
        "revoked": (),
    },
    order_by="tested_on, id",
)

SHIPMENT_STATUSES = ("planned", "dispatched", "delivered", "cancelled")

RDF_SHIPMENT_SPEC = EntitySpec(
    name="rdf-shipment",
    table="rdf_shipments",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        text_field("destination"),
        date_field("shipped_on"),
        int_field("grams", minimum=0, default=0),
        int_field("bales", minimum=0, default=0),
        cents_field("value_cents"),
        cents_field("freight_cents"),
        bp_field("handling_bp"),
        cents_field("total_cents"),
        status_field(SHIPMENT_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("dispatched", "cancelled"),
        "dispatched": ("delivered",),
        "delivered": (),
        "cancelled": (),
    },
    order_by="shipped_on, id",
)

TARGET_STATUSES = ("draft", "active", "met", "missed", "closed")

RDF_TARGET_SPEC = EntitySpec(
    name="rdf-target",
    table="rdf_targets",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("target_grams", minimum=0, default=0),
        int_field("achieved_grams", minimum=0, default=0),
        int_field("attainment_bp", minimum=0, default=0),
        int_field("bonus_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(TARGET_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "closed"),
        "active": ("met", "missed", "closed"),
        "met": ("closed",),
        "missed": ("closed",),
        "closed": (),
    },
    order_by="starts_on, id",
)

RDF_SPECS = (
    RDF_FEEDSTOCK_SPEC,
    RDF_BATCH_SPEC,
    RDF_BALE_SPEC,
    AGGREGATE_LOT_SPEC,
    FINES_LOT_SPEC,
    CALORIFIC_TEST_SPEC,
    RDF_SHIPMENT_SPEC,
    RDF_TARGET_SPEC,
)


def register_rdf(registry: SpecRegistry) -> None:
    for spec in RDF_SPECS:
        registry.register(spec)
