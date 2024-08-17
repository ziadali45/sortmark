"""Residual disposal entity specs: streams, contractors, cells.

What sorting cannot sell leaves as residual: fines, rejects and
mixed residue. Each stream declares how much contamination its
disposal route tolerates and what share could still be diverted.
Contractors carry the gate fee, haul rate and landfill tax they
charge per tonne; landfill cells track filled weight against
permitted capacity. Weights are integer kilograms, money integer
cents and shares integer basis points throughout.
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
    kg_field,
    optional_ref_field,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

STREAM_KINDS = (
    "fines",
    "rejects",
    "glass_fines",
    "organics_residue",
    "mixed_residual",
    "hazardous",
)
STREAM_STATUSES = ("active", "paused", "retired")

RESIDUAL_STREAM_SPEC = EntitySpec(
    name="residual-stream",
    table="residual_streams",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", STREAM_KINDS, default="mixed_residual"),
        kg_field("expected_kg_per_day", default=0),
        bp_field("contamination_limit_bp", default=1000),
        bp_field("divertible_bp", default=0),
        status_field(STREAM_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

CONTRACTOR_STATUSES = ("active", "suspended", "retired")

DISPOSAL_CONTRACTOR_SPEC = EntitySpec(
    name="disposal-contractor",
    table="disposal_contractors",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        text_field("permit_no"),
        cents_field("gate_fee_cents_per_tonne"),
        cents_field("haul_cents_per_tonne"),
        cents_field("tax_cents_per_tonne"),
        status_field(CONTRACTOR_STATUSES, "active"),
    ),
    transitions={
        "active": ("suspended", "retired"),
        "suspended": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

CELL_STATUSES = ("open", "filling", "capping", "closed")

LANDFILL_CELL_SPEC = EntitySpec(
    name="landfill-cell",
    table="landfill_cells",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("contractor_id", "disposal-contractor"),
        text_field("label"),
        kg_field("capacity_kg", default=1000000),
        kg_field("filled_kg", default=0),
        date_field("opened_on"),
        status_field(CELL_STATUSES, "open"),
    ),
    transitions={
        "open": ("filling", "capping", "closed"),
        "filling": ("capping", "closed"),
        "capping": ("closed",),
        "closed": (),
    },
    order_by="label, id",
)

LOAD_STATUSES = ("dispatched", "accepted", "rejected", "void")

DISPOSAL_LOAD_SPEC = EntitySpec(
    name="disposal-load",
    table="disposal_loads",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("stream_id", "residual-stream"),
        ref_field("contractor_id", "disposal-contractor"),
        optional_ref_field("cell_id", "landfill-cell"),
        date_field("dispatched_on"),
        kg_field("net_kg", default=0),
        bp_field("contamination_bp", default=0),
        cents_field("gate_fee_cents"),
        cents_field("haul_cents"),
        cents_field("tax_cents"),
        cents_field("surcharge_cents"),
        cents_field("total_cents"),
        status_field(LOAD_STATUSES, "dispatched"),
    ),
    transitions={
        "dispatched": ("accepted", "rejected", "void"),
        "accepted": ("void",),
        "rejected": ("void",),
        "void": (),
    },
    order_by="dispatched_on, id",
)

CREDIT_STATUSES = ("issued", "redeemed", "expired", "void")

DIVERSION_CREDIT_SPEC = EntitySpec(
    name="diversion-credit",
    table="diversion_credits",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("stream_id", "residual-stream"),
        text_field("scheme"),
        date_field("credited_on"),
        kg_field("diverted_kg", default=0),
        cents_field("rate_cents_per_tonne"),
        cents_field("value_cents"),
        optional_text_field("expires_on"),
        status_field(CREDIT_STATUSES, "issued"),
    ),
    transitions={
        "issued": ("redeemed", "expired", "void"),
        "redeemed": (),
        "expired": ("void",),
        "void": (),
    },
    order_by="credited_on, id",
)

LEACHATE_SAMPLE_SPEC = EntitySpec(
    name="leachate-sample",
    table="leachate_samples",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("cell_id", "landfill-cell"),
        date_field("sampled_on"),
        text_field("sampler"),
        int_field("ph_x10", minimum=0, default=70),
        int_field("ammonia_mg_l_x10", minimum=0, default=0),
        int_field("cod_mg_l", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="sampled_on, id",
)

GAS_FLARE_SPEC = EntitySpec(
    name="gas-flare-reading",
    table="gas_flare_readings",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("cell_id", "landfill-cell"),
        date_field("read_on"),
        text_field("operator"),
        bp_field("methane_bp", default=0),
        int_field("flow_m3_per_hour", minimum=0, default=0),
        int_field("flare_temp_c", minimum=0, default=0),
        int_field("uptime_minutes", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="read_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

DIVERSION_TARGET_SPEC = EntitySpec(
    name="diversion-target",
    table="diversion_targets",
    fields=(
        code_field(),
        facility_ref(),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=30),
        bp_field("target_bp", default=0),
        kg_field("inbound_kg", default=0),
        kg_field("diverted_kg", default=0),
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

RESIDUAL_SPECS = (
    RESIDUAL_STREAM_SPEC,
    DISPOSAL_CONTRACTOR_SPEC,
    LANDFILL_CELL_SPEC,
    DISPOSAL_LOAD_SPEC,
    DIVERSION_CREDIT_SPEC,
    LEACHATE_SAMPLE_SPEC,
    GAS_FLARE_SPEC,
    DIVERSION_TARGET_SPEC,
)


def register_residual(registry: SpecRegistry) -> None:
    for spec in RESIDUAL_SPECS:
        registry.register(spec)
