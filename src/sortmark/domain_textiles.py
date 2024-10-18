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
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    kg_field,
    optional_party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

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
