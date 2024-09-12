"""Carbon accounting entity specs: factors, inventories, offsets.

A recovery plant's greenhouse gas account rests on published
emission factors applied to measured activity: diesel burned,
electricity drawn, haulage bought in. Activities snapshot the
factor and scope they were computed with, so a later factor
revision never restates history. Inventories close a period by
scope, offset credits are retired against what remains, and
reduction projects and targets track the way down. Kilograms of
CO2e, cents and basis points are integers throughout.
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
    optional_facility_ref,
    optional_ref_field,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SCOPES = ("scope1", "scope2", "scope3")
FACTOR_STATUSES = ("draft", "active", "superseded", "retired")

EMISSION_FACTOR_SPEC = EntitySpec(
    name="emission-factor",
    table="emission_factors",
    fields=(
        code_field(),
        optional_facility_ref(),
        text_field("label"),
        choice_field("scope", SCOPES, default="scope1"),
        text_field("category"),
        text_field("unit"),
        int_field("factor_milli_kg_per_unit", minimum=0, default=0),
        date_field("valid_from"),
        optional_text_field("valid_to"),
        text_field("source"),
        status_field(FACTOR_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "retired"),
        "active": ("superseded", "retired"),
        "superseded": ("retired",),
        "retired": (),
    },
    order_by="scope, category, id",
)

INVENTORY_STATUSES = ("draft", "open", "closed", "verified")

GHG_INVENTORY_SPEC = EntitySpec(
    name="ghg-inventory",
    table="ghg_inventories",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=365),
        int_field("base_year", minimum=2000, default=2025),
        kg_field("scope1_kg", default=0),
        kg_field("scope2_kg", default=0),
        kg_field("scope3_kg", default=0),
        kg_field("total_kg", default=0),
        status_field(INVENTORY_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("open",),
        "open": ("closed",),
        "closed": ("open", "verified"),
        "verified": (),
    },
    order_by="period_start, id",
)

CARBON_ACTIVITY_SPEC = EntitySpec(
    name="carbon-activity",
    table="carbon_activities",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("factor_id", "emission-factor"),
        optional_ref_field("inventory_id", "ghg-inventory"),
        date_field("activity_on"),
        choice_field("scope", SCOPES, default="scope1"),
        text_field("category"),
        int_field("quantity_milliunits", minimum=0, default=0),
        int_field("factor_milli_kg_per_unit", minimum=0, default=0),
        kg_field("kg_co2e", default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="activity_on, id",
)

CREDIT_STATUSES = ("held", "partially_retired", "fully_retired", "expired", "cancelled")

OFFSET_CREDIT_SPEC = EntitySpec(
    name="offset-credit",
    table="offset_credits",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        text_field("registry"),
        int_field("vintage_year", minimum=2000, default=2025),
        kg_field("quantity_kg", default=0),
        kg_field("retired_kg", default=0),
        cents_field("price_cents_per_tonne"),
        cents_field("total_cost_cents"),
        date_field("purchased_on"),
        optional_text_field("expires_on"),
        status_field(CREDIT_STATUSES, "held"),
    ),
    transitions={
        "held": ("partially_retired", "fully_retired", "expired", "cancelled"),
        "partially_retired": ("held", "fully_retired", "expired"),
        "fully_retired": ("held", "partially_retired"),
        "expired": (),
        "cancelled": (),
    },
    order_by="purchased_on, id",
)

OFFSET_RETIREMENT_SPEC = EntitySpec(
    name="offset-retirement",
    table="offset_retirements",
    fields=(
        code_field(),
        ref_field("credit_id", "offset-credit"),
        optional_ref_field("inventory_id", "ghg-inventory"),
        date_field("retired_on"),
        kg_field("quantity_kg", default=0),
        text_field("beneficiary"),
        text_field("reason"),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="retired_on, id",
)

PROJECT_KINDS = (
    "energy_efficiency",
    "fleet_electrification",
    "methane_capture",
    "process_change",
    "renewable_power",
    "waste_diversion",
)
PROJECT_STATUSES = ("proposed", "approved", "active", "completed", "cancelled")

REDUCTION_PROJECT_SPEC = EntitySpec(
    name="reduction-project",
    table="reduction_projects",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", PROJECT_KINDS, default="energy_efficiency"),
        date_field("starts_on"),
        kg_field("expected_annual_saving_kg", default=0),
        kg_field("realised_saving_kg", default=0),
        cents_field("capex_cents"),
        cents_field("annual_saving_cents"),
        int_field("lifetime_years", minimum=1, default=10),
        status_field(PROJECT_STATUSES, "proposed"),
    ),
    transitions={
        "proposed": ("approved", "cancelled"),
        "approved": ("active", "cancelled"),
        "active": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="starts_on, id",
)

OPINIONS = ("unqualified", "qualified", "adverse", "disclaimer")
STATEMENT_STATUSES = ("draft", "issued", "withdrawn")

VERIFICATION_SPEC = EntitySpec(
    name="verification-statement",
    table="verification_statements",
    fields=(
        code_field(),
        ref_field("inventory_id", "ghg-inventory"),
        text_field("verifier"),
        date_field("issued_on"),
        choice_field("opinion", OPINIONS, default="unqualified"),
        bp_field("materiality_bp", default=500),
        kg_field("verified_kg", default=0),
        kg_field("discrepancy_kg", default=0),
        status_field(STATEMENT_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("issued", "withdrawn"),
        "issued": ("withdrawn",),
        "withdrawn": (),
    },
    order_by="issued_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

CARBON_TARGET_SPEC = EntitySpec(
    name="carbon-target",
    table="carbon_targets",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        int_field("base_year", minimum=2000, default=2025),
        kg_field("base_kg", default=0),
        int_field("target_year", minimum=2000, default=2030),
        bp_field("reduction_bp"),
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
    order_by="target_year, id",
)

CARBON_SPECS = (
    EMISSION_FACTOR_SPEC,
    GHG_INVENTORY_SPEC,
    CARBON_ACTIVITY_SPEC,
    OFFSET_CREDIT_SPEC,
    OFFSET_RETIREMENT_SPEC,
    REDUCTION_PROJECT_SPEC,
    VERIFICATION_SPEC,
    CARBON_TARGET_SPEC,
)


def register_carbon(registry: SpecRegistry) -> None:
    for spec in CARBON_SPECS:
        registry.register(spec)
