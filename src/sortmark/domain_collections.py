"""Collections entity specs: rounds, stops, containers, crews.

Kerbside and commercial collections feed the plant: a round
visits planned stops for a council or customer, containers sit
on customer sites and are exchanged when full, missed stops are
reported and rescheduled, crews roster against rounds, and each
round is weighed back at the plant. Weights are integer
kilograms and crew time whole minutes.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_material_ref,
    optional_party_ref,
    optional_ref_field,
    party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

ROUND_STATUSES = ("planned", "in_progress", "completed", "cancelled")

COLLECTION_ROUND_SPEC = EntitySpec(
    name="collection-round",
    table="collection_rounds",
    fields=(
        code_field(),
        facility_ref(),
        party_ref(),
        optional_material_ref(),
        date_field("round_on"),
        optional_ref_field("vehicle_id", "vehicle"),
        text_field("driver"),
        int_field("planned_stops", minimum=0, default=0),
        int_field("completed_stops", minimum=0, default=0),
        kg_field("planned_kg", default=0),
        kg_field("collected_kg", default=0),
        status_field(ROUND_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("in_progress", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="round_on, id",
)

STOP_STATUSES = ("pending", "collected", "missed", "skipped")

COLLECTION_STOP_SPEC = EntitySpec(
    name="collection-stop",
    table="collection_stops",
    fields=(
        code_field(),
        ref_field("round_id", "collection-round"),
        text_field("customer"),
        text_field("address"),
        int_field("sequence", minimum=1, default=1),
        kg_field("expected_kg", default=0),
        kg_field("collected_kg", default=0),
        status_field(STOP_STATUSES, "pending"),
    ),
    transitions={
        "pending": ("collected", "missed", "skipped"),
        "collected": (),
        "missed": ("collected", "skipped"),
        "skipped": (),
    },
    order_by="round_id, sequence, id",
)

CONTAINER_KINDS = ("skip", "bin", "compactor", "roll_on")
CONTAINER_STATUSES = ("available", "on_site", "full", "maintenance", "retired")

CONTAINER_ASSET_SPEC = EntitySpec(
    name="container-asset",
    table="container_assets",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        choice_field("kind", CONTAINER_KINDS, default="skip"),
        kg_field("capacity_kg"),
        kg_field("current_kg", default=0),
        text_field("location"),
        status_field(CONTAINER_STATUSES, "available"),
    ),
    transitions={
        "available": ("on_site", "maintenance", "retired"),
        "on_site": ("full", "available", "maintenance"),
        "full": ("available", "maintenance"),
        "maintenance": ("available", "retired"),
        "retired": (),
    },
    order_by="location, id",
)

DELIVERY_ACTIONS = ("deliver", "exchange", "remove")
DELIVERY_STATUSES = ("scheduled", "completed", "cancelled")

CONTAINER_DELIVERY_SPEC = EntitySpec(
    name="container-delivery",
    table="container_deliveries",
    fields=(
        code_field(),
        ref_field("container_id", "container-asset"),
        party_ref(),
        date_field("delivered_on"),
        choice_field("action", DELIVERY_ACTIONS, default="deliver"),
        kg_field("quantity_kg", default=0),
        status_field(DELIVERY_STATUSES, "scheduled"),
    ),
    transitions={
        "scheduled": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="delivered_on, id",
)
