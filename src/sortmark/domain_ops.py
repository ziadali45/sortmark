"""Operations entity specs: load, bale, shipment, equipment, incident."""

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

LOAD_SPEC = EntitySpec(
    name="load",
    table="inbound_loads",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        kg_field("gross_kg"),
        kg_field("tare_kg"),
        kg_field("net_kg", default=0),
        bp_field("contamination_bp"),
        date_field("arrived_on"),
        status_field(("received", "accepted", "rejected", "processed"), "received"),
    ),
    status_field="status",
    transitions={
        "received": ("accepted", "rejected"),
        "accepted": ("processed",),
        "rejected": (),
        "processed": (),
    },
)

BALE_SPEC = EntitySpec(
    name="bale",
    table="bales",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        optional_ref_field("line_id", "line"),
        kg_field("weight_kg"),
        bp_field("contamination_bp"),
        status_field(("stored", "reserved", "shipped", "rejected"), "stored"),
        choice_field("grade", ("ungraded", "a", "b", "c", "reject"), default="ungraded"),
        date_field("produced_on"),
    ),
    status_field="status",
    transitions={
        "stored": ("reserved", "rejected"),
        "reserved": ("shipped", "stored"),
        "shipped": (),
        "rejected": (),
    },
)

SHIPMENT_SPEC = EntitySpec(
    name="shipment",
    table="shipments",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        int_field("bale_count", default=0),
        kg_field("total_kg", default=0),
        cents_field("price_cents_per_tonne"),
        cents_field("total_cents"),
        optional_text_field("shipped_on"),
        status_field(("draft", "confirmed", "dispatched", "delivered", "cancelled"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("confirmed", "cancelled"),
        "confirmed": ("dispatched", "cancelled"),
        "dispatched": ("delivered",),
        "delivered": (),
        "cancelled": (),
    },
)

EQUIPMENT_SPEC = EntitySpec(
    name="equipment",
    table="equipment",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("name"),
        choice_field(
            "kind",
            ("baler", "conveyor", "optical_sorter", "shredder", "loader", "other"),
        ),
        date_field("installed_on"),
        int_field("service_interval_days", minimum=1, default=90),
        optional_text_field("last_service_on"),
        status_field(("operational", "maintenance", "out_of_service"), "operational"),
    ),
    status_field="status",
    transitions={
        "operational": ("maintenance", "out_of_service"),
        "maintenance": ("operational", "out_of_service"),
        "out_of_service": ("maintenance",),
    },
)

INCIDENT_SPEC = EntitySpec(
    name="incident",
    table="incidents",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("title"),
        choice_field("severity", ("minor", "major", "critical"), default="minor"),
        date_field("reported_on"),
        status_field(("open", "investigating", "resolved", "closed"), "open"),
    ),
    status_field="status",
    transitions={
        "open": ("investigating", "resolved"),
        "investigating": ("resolved",),
        "resolved": ("closed", "open"),
        "closed": (),
    },
)


def register_ops(registry: SpecRegistry) -> None:
    for spec in (LOAD_SPEC, BALE_SPEC, SHIPMENT_SPEC, EQUIPMENT_SPEC, INCIDENT_SPEC):
        registry.register(spec)
