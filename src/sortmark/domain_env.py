"""Environment entity specs: disposal, residue, emissions, effluent.

Six entities cover what leaves a materials recovery facility other
than product: residue loads to disposal sites, stack emission
readings, effluent samples, boundary noise readings, and the permit
conditions that set the limits and deadlines for all of them.
Concentrations are integer milli-units (value times 1000) and noise
is integer tenths of a decibel, matching the schema.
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
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SITE_KINDS = ("landfill", "incinerator", "compost", "digestion", "transfer")

EMISSION_PARAMETERS = (
    "dust",
    "pm10",
    "pm25",
    "nox",
    "so2",
    "co",
    "voc",
    "odour",
)

EFFLUENT_PARAMETERS = (
    "cod",
    "bod",
    "suspended_solids",
    "ammonia",
    "oil_grease",
    "ph",
    "temperature",
)

PERMIT_CATEGORIES = (
    "emissions",
    "effluent",
    "noise",
    "residue",
    "reporting",
    "other",
)

DISPOSAL_SITE_SPEC = EntitySpec(
    name="disposal-site",
    table="disposal_sites",
    fields=(
        code_field(),
        text_field("name"),
        choice_field("kind", SITE_KINDS),
        ref_field("party_id", "party"),
        optional_text_field("city"),
        cents_field("rate_cents_per_tonne"),
        cents_field("gate_fee_cents"),
        bp_field("tax_bp"),
        int_field("capacity_kg_per_day", minimum=0, default=0),
        optional_text_field("permit_ref"),
        status_field(("active", "suspended", "closed"), "active"),
    ),
    status_field="status",
    transitions={
        "active": ("suspended", "closed"),
        "suspended": ("active", "closed"),
        "closed": (),
    },
)

RESIDUE_LOAD_SPEC = EntitySpec(
    name="residue-load",
    table="residue_loads",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("disposal_site_id", "disposal-site"),
        optional_ref_field("material_id", "material"),
        optional_ref_field("party_id", "party"),
        kg_field("gross_kg"),
        kg_field("tare_kg"),
        kg_field("net_kg", default=0),
        cents_field("cost_cents"),
        date_field("dispatched_on"),
        optional_text_field("accepted_on"),
        status_field(
            ("planned", "dispatched", "accepted", "rejected", "cancelled"),
            "planned",
        ),
    ),
    status_field="status",
    transitions={
        "planned": ("dispatched", "cancelled"),
        "dispatched": ("accepted", "rejected"),
        "rejected": ("planned", "cancelled"),
        "accepted": (),
        "cancelled": (),
    },
)

EMISSION_READING_SPEC = EntitySpec(
    name="emission-reading",
    table="emission_readings",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("parameter", EMISSION_PARAMETERS),
        int_field("value_milli", minimum=0),
        int_field("limit_milli", minimum=1),
        optional_text_field("source"),
        date_field("measured_on"),
        choice_field(
            "classification",
            ("unclassified", "compliant", "warning", "breach", "severe"),
            default="unclassified",
        ),
        status_field(("recorded", "verified", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("verified", "void"), "verified": ("void",), "void": ()},
)


EFFLUENT_SAMPLE_SPEC = EntitySpec(
    name="effluent-sample",
    table="effluent_samples",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("parameter", EFFLUENT_PARAMETERS),
        int_field("value_milli", minimum=0),
        int_field("limit_milli", minimum=1),
        optional_text_field("sample_point"),
        date_field("sampled_on"),
        optional_text_field("retest_due_on"),
        status_field(
            ("recorded", "compliant", "noncompliant", "retest_pending", "void"),
            "recorded",
        ),
    ),
    status_field="status",
    transitions={
        "recorded": ("compliant", "noncompliant", "void"),
        "compliant": ("void",),
        "noncompliant": ("retest_pending", "void"),
        "retest_pending": ("compliant", "noncompliant", "void"),
        "void": (),
    },
)

NOISE_READING_SPEC = EntitySpec(
    name="noise-reading",
    table="noise_readings",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("location"),
        int_field("decibel_tenths", minimum=0),
        int_field("limit_tenths", minimum=1, default=700),
        choice_field("period", ("day", "evening", "night"), default="day"),
        date_field("measured_on"),
        status_field(("recorded", "verified", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("verified", "void"), "verified": ("void",), "void": ()},
)

PERMIT_CONDITION_SPEC = EntitySpec(
    name="permit-condition",
    table="permit_conditions",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("title"),
        choice_field("category", PERMIT_CATEGORIES),
        date_field("due_on"),
        int_field("frequency_days", minimum=0, default=0),
        optional_text_field("last_done_on"),
        status_field(("open", "due", "overdue", "met", "waived"), "open"),
    ),
    status_field="status",
    transitions={
        "open": ("due", "met", "waived"),
        "due": ("overdue", "met", "waived"),
        "overdue": ("met", "waived"),
        "met": ("open",),
        "waived": (),
    },
)

ENV_SPECS = (
    DISPOSAL_SITE_SPEC,
    RESIDUE_LOAD_SPEC,
    EMISSION_READING_SPEC,
    EFFLUENT_SAMPLE_SPEC,
    NOISE_READING_SPEC,
    PERMIT_CONDITION_SPEC,
)


def register_env(registry: SpecRegistry) -> None:
    for spec in ENV_SPECS:
        registry.register(spec)
