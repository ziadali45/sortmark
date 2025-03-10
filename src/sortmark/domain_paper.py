"""Paper and cardboard entity specs: grades, bales, fibre lots.

Recovered paper is bought and sold on dry fibre, not on the
water it happens to carry, so every weight here is integer
grams and every moisture, prohibitives and outthrow share is
integer basis points. A grade declares the moisture the plant
targets, the contamination it tolerates and the base price a
dry-corrected tonne earns; bales are judged against their
grade at the gate and fibre lots carry the stock shipments
draw down.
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
    optional_ref_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

GRADE_FAMILIES = (
    "occ",
    "kraft",
    "newsprint",
    "mixed",
    "white",
    "liquid_packaging",
)
GRADE_STATUSES = ("active", "paused", "retired")

PAPER_GRADE_SPEC = EntitySpec(
    name="paper-grade",
    table="paper_grades",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("family", GRADE_FAMILIES, default="mixed"),
        bp_field("moisture_limit_bp", default=1200),
        bp_field("target_moisture_bp", default=1000),
        bp_field("prohibitives_limit_bp", default=100),
        bp_field("outthrow_limit_bp", default=300),
        cents_field("base_price_cents_per_tonne"),
        status_field(GRADE_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

BALE_STATUSES = ("received", "accepted", "rejected", "pulped", "void")

PAPER_BALE_SPEC = EntitySpec(
    name="paper-bale",
    table="paper_bales",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("grade_id", "paper-grade"),
        text_field("supplier"),
        date_field("received_on"),
        kg_field("gross_g", default=0),
        kg_field("tare_g", default=0),
        kg_field("net_g", default=0),
        kg_field("dry_g", default=0),
        bp_field("moisture_bp", default=0),
        bp_field("prohibitives_bp", default=0),
        bp_field("outthrow_bp", default=0),
        status_field(BALE_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "rejected", "void"),
        "accepted": ("rejected", "pulped", "void"),
        "rejected": ("void",),
        "pulped": ("accepted",),
        "void": (),
    },
    order_by="received_on, id",
)

MOISTURE_TEST_SPEC = EntitySpec(
    name="moisture-test",
    table="moisture_tests",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("bale_id", "paper-bale"),
        optional_ref_field("fibre_lot_id", "fibre-lot"),
        date_field("tested_on"),
        text_field("tester"),
        kg_field("sample_wet_g", default=0),
        kg_field("sample_dry_g", default=0),
        bp_field("moisture_bp", default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="tested_on, id",
)

PULPER_STATUSES = ("charged", "completed", "void")

PULPER_BATCH_SPEC = EntitySpec(
    name="pulper-batch",
    table="pulper_batches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("bale_id", "paper-bale"),
        date_field("charged_on"),
        text_field("operator"),
        kg_field("input_g", default=0),
        kg_field("input_dry_g", default=0),
        int_field("water_litres", minimum=0, default=0),
        status_field(PULPER_STATUSES, "charged"),
    ),
    transitions={"charged": ("completed", "void"), "completed": (), "void": ()},
    order_by="charged_on, id",
)

FIBRE_LOT_STATUSES = ("available", "sealed", "depleted", "closed")

FIBRE_LOT_SPEC = EntitySpec(
    name="fibre-lot",
    table="fibre_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("grade_id", "paper-grade"),
        optional_ref_field("pulper_batch_id", "pulper-batch"),
        date_field("produced_on"),
        kg_field("capacity_g", default=500000000),
        kg_field("net_g", default=0),
        kg_field("dry_g", default=0),
        kg_field("stock_g", default=0),
        bp_field("moisture_bp", default=0),
        bp_field("brightness_bp", default=0),
        status_field(FIBRE_LOT_STATUSES, "available"),
    ),
    transitions={
        "available": ("sealed", "depleted", "closed"),
        "sealed": ("available", "closed"),
        "depleted": ("available", "closed"),
        "closed": (),
    },
    order_by="produced_on, id",
)

REPULP_STATUSES = ("completed", "void")

REPULP_RUN_SPEC = EntitySpec(
    name="repulp-run",
    table="repulp_runs",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("pulper_batch_id", "pulper-batch"),
        ref_field("fibre_lot_id", "fibre-lot"),
        date_field("run_on"),
        text_field("operator"),
        kg_field("input_g", default=0),
        kg_field("fibre_g", default=0),
        kg_field("reject_g", default=0),
        kg_field("loss_g", default=0),
        bp_field("yield_bp", default=0),
        status_field(REPULP_STATUSES, "completed"),
    ),
    transitions={"completed": ("void",), "void": ()},
    order_by="run_on, id",
)

SHIPMENT_STATUSES = ("dispatched", "delivered", "void")

PAPER_SHIPMENT_SPEC = EntitySpec(
    name="paper-shipment",
    table="paper_shipments",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("fibre_lot_id", "fibre-lot"),
        text_field("buyer"),
        date_field("shipped_on"),
        kg_field("net_g", default=0),
        kg_field("billable_g", default=0),
        kg_field("dry_g", default=0),
        bp_field("moisture_bp", default=0),
        bp_field("prohibitives_bp", default=0),
        cents_field("price_cents_per_tonne"),
        cents_field("gross_cents"),
        cents_field("deduction_cents"),
        cents_field("haul_cents"),
        cents_field("net_cents"),
        status_field(SHIPMENT_STATUSES, "dispatched"),
    ),
    transitions={
        "dispatched": ("delivered", "void"),
        "delivered": (),
        "void": (),
    },
    order_by="shipped_on, id",
)

REJECT_STATUSES = ("pending", "removed", "void")

REJECT_LOAD_SPEC = EntitySpec(
    name="reject-load",
    table="reject_loads",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("repulp_run_id", "repulp-run"),
        text_field("destination"),
        date_field("removed_on"),
        kg_field("net_g", default=0),
        bp_field("moisture_bp", default=0),
        cents_field("disposal_cents"),
        status_field(REJECT_STATUSES, "pending"),
    ),
    transitions={"pending": ("removed", "void"), "removed": (), "void": ()},
    order_by="removed_on, id",
)

PAPER_SPECS = (
    PAPER_GRADE_SPEC,
    PAPER_BALE_SPEC,
    MOISTURE_TEST_SPEC,
    PULPER_BATCH_SPEC,
    FIBRE_LOT_SPEC,
    REPULP_RUN_SPEC,
    PAPER_SHIPMENT_SPEC,
    REJECT_LOAD_SPEC,
)


def register_paper(registry: SpecRegistry) -> None:
    for spec in PAPER_SPECS:
        registry.register(spec)
