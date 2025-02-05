"""Plastics recycling entity specs.

Baled post-consumer plastic arrives by resin type, is sampled
for contamination, washed, flaked and extruded into pellets
for shipment. A resin type carries the contamination limit,
the purity floor and the bale, flake and pellet prices that
grade and value each stage. Kilograms (sample grams), cents
and basis points are integers throughout.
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
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

RESIN_CODES = ("pet", "hdpe", "pvc", "ldpe", "pp", "ps", "other")
RESIN_STATUSES = ("draft", "active", "retired")

RESIN_TYPE_SPEC = EntitySpec(
    name="resin-type",
    table="resin_types",
    fields=(
        code_field(),
        text_field("label"),
        choice_field("resin_code", RESIN_CODES, default="pet"),
        bp_field("contamination_limit_bp", default=800),
        bp_field("min_purity_bp", default=9000),
        cents_field("bale_price_cents_per_kg"),
        cents_field("flake_price_cents_per_kg"),
        cents_field("pellet_price_cents_per_kg"),
        status_field(RESIN_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
    order_by="resin_code, id",
)

BALE_GRADES = ("premium", "standard", "downgrade", "reject")
BALE_STATUSES = ("received", "graded", "washed", "processed", "rejected")

PLASTIC_BALE_SPEC = EntitySpec(
    name="plastic-bale",
    table="plastic_bales",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("resin_id", "resin-type"),
        optional_party_ref(),
        date_field("received_on"),
        kg_field("gross_kg", default=0),
        bp_field("contamination_bp"),
        kg_field("net_kg", default=0),
        choice_field("bale_grade", BALE_GRADES, default="standard"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(BALE_STATUSES, "received"),
    ),
    transitions={
        "received": ("graded", "rejected"),
        "graded": ("washed", "rejected"),
        "washed": ("processed",),
        "processed": (),
        "rejected": (),
    },
    order_by="received_on, id",
)

SAMPLE_VERDICTS = ("pass", "marginal", "fail")

CONTAMINATION_SAMPLE_SPEC = EntitySpec(
    name="contamination-sample",
    table="contamination_samples",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("bale_id", "plastic-bale"),
        date_field("sampled_on"),
        int_field("sample_grams", minimum=0, default=0),
        int_field("contaminant_grams", minimum=0, default=0),
        bp_field("contamination_bp"),
        choice_field("verdict", SAMPLE_VERDICTS, default="pass"),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="sampled_on, id",
)

WASH_LINE_RUN_SPEC = EntitySpec(
    name="wash-line-run",
    table="wash_line_runs",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("bale_id", "plastic-bale"),
        date_field("run_on"),
        kg_field("input_kg", default=0),
        kg_field("washed_kg", default=0),
        kg_field("loss_kg", default=0),
        int_field("minutes", minimum=0, default=0),
        bp_field("loss_bp"),
        kg_field("throughput_kg_per_hour", default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="run_on, id",
)
