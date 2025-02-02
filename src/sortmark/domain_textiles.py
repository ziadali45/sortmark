"""Textile and fibre recovery entity specs.

Collected clothing arrives from banks, kerbside rounds and
retail take-back as lots whose fibre composition is declared in
basis points. A sorting line splits a lot into wearable reuse,
rag feedstock and recovered fibre; what cannot be recovered is
residue. Garments are graded by wear, rags are cut to order,
and recovered fibre is pressed into bales priced by grade.
Kilograms, cents and basis points are integers throughout.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    RECORDED_TRANSITIONS,
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_party_ref,
    optional_ref_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SOURCE_KINDS = (
    "charity_bank",
    "kerbside",
    "retail_takeback",
    "commercial",
    "municipal",
)
SOURCE_STATUSES = ("active", "paused", "retired")

TEXTILE_SOURCE_SPEC = EntitySpec(
    name="textile-source",
    table="textile_sources",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        choice_field("kind", SOURCE_KINDS, default="charity_bank"),
        kg_field("expected_kg_per_week", default=0),
        bp_field("contamination_limit_bp", default=1500),
        status_field(SOURCE_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="kind, id",
)

LOT_STATUSES = ("received", "sorted", "processed", "rejected")

TEXTILE_LOT_SPEC = EntitySpec(
    name="textile-lot",
    table="textile_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "textile-source"),
        date_field("received_on"),
        kg_field("gross_kg", default=0),
        bp_field("contamination_bp"),
        kg_field("net_kg", default=0),
        bp_field("cotton_bp"),
        bp_field("polyester_bp"),
        bp_field("wool_bp"),
        bp_field("other_bp"),
        status_field(LOT_STATUSES, "received"),
    ),
    transitions={
        "received": ("sorted", "rejected"),
        "sorted": ("received", "processed"),
        "processed": (),
        "rejected": (),
    },
    order_by="received_on, id",
)

FIBRES = ("cotton", "polyester", "wool", "mixed", "synthetic")
GRADE_STATUSES = ("draft", "active", "retired")

FIBRE_GRADE_SPEC = EntitySpec(
    name="fibre-grade",
    table="fibre_grades",
    fields=(
        code_field(),
        text_field("label"),
        choice_field("fibre", FIBRES, default="cotton"),
        bp_field("min_purity_bp", default=8000),
        cents_field("price_cents_per_kg"),
        status_field(GRADE_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
    order_by="fibre, id",
)

SORTING_RUN_SPEC = EntitySpec(
    name="sorting-line-run",
    table="sorting_line_runs",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("lot_id", "textile-lot"),
        date_field("run_on"),
        kg_field("input_kg", default=0),
        kg_field("reuse_kg", default=0),
        kg_field("rag_kg", default=0),
        kg_field("fibre_kg", default=0),
        kg_field("residue_kg", default=0),
        int_field("minutes", minimum=0, default=0),
        bp_field("yield_bp"),
        kg_field("throughput_kg_per_hour", default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="run_on, id",
)

REUSE_GRADES = ("premium", "standard", "export", "downgrade")
REUSE_STATUSES = ("graded", "listed", "sold", "downgraded")

GARMENT_REUSE_SPEC = EntitySpec(
    name="garment-reuse-batch",
    table="garment_reuse_batches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("lot_id", "textile-lot"),
        date_field("graded_on"),
        choice_field("reuse_grade", REUSE_GRADES, default="standard"),
        bp_field("wear_score_bp"),
        int_field("item_count", minimum=0, default=0),
        kg_field("weight_kg", default=0),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(REUSE_STATUSES, "graded"),
    ),
    transitions={
        "graded": ("listed", "downgraded"),
        "listed": ("sold", "downgraded"),
        "sold": (),
        "downgraded": (),
    },
    order_by="graded_on, id",
)

RAG_STATUSES = ("planned", "cutting", "completed", "cancelled")

RAG_ORDER_SPEC = EntitySpec(
    name="rag-cutting-order",
    table="rag_cutting_orders",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("lot_id", "textile-lot"),
        date_field("ordered_on"),
        kg_field("input_kg", default=0),
        kg_field("output_kg", default=0),
        kg_field("waste_kg", default=0),
        bp_field("yield_bp"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(RAG_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("cutting", "cancelled"),
        "cutting": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="ordered_on, id",
)

BALE_STATUSES = ("pressed", "stored", "sold", "rejected")

FIBRE_BALE_SPEC = EntitySpec(
    name="fibre-bale",
    table="fibre_bales",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("grade_id", "fibre-grade"),
        optional_ref_field("lot_id", "textile-lot"),
        date_field("produced_on"),
        kg_field("weight_kg", default=0),
        bp_field("purity_bp"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(BALE_STATUSES, "pressed"),
    ),
    transitions={
        "pressed": ("stored", "rejected"),
        "stored": ("sold", "rejected"),
        "sold": (),
        "rejected": (),
    },
    order_by="produced_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

TEXTILE_TARGET_SPEC = EntitySpec(
    name="textile-target",
    table="textile_targets",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=365),
        kg_field("target_kg", default=0),
        kg_field("current_kg", default=0),
        status_field(TARGET_STATUSES, "active"),
    ),
    transitions={
        "active": ("met", "missed", "closed"),
        "met": ("closed",),
        "missed": ("closed",),
        "closed": (),
    },
    order_by="period_start, id",
)

TEXTILES_SPECS = (
    TEXTILE_SOURCE_SPEC,
    TEXTILE_LOT_SPEC,
    FIBRE_GRADE_SPEC,
    SORTING_RUN_SPEC,
    GARMENT_REUSE_SPEC,
    RAG_ORDER_SPEC,
    FIBRE_BALE_SPEC,
    TEXTILE_TARGET_SPEC,
)


def register_textiles(registry: SpecRegistry) -> None:
    for spec in TEXTILES_SPECS:
        registry.register(spec)
