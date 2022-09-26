"""Operations entity specs: load, bale, shipment, equipment, incident."""

from __future__ import annotations

from functools import partial

from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import (
    optional_text,
    require_cents,
    require_choice,
    require_code,
    require_date,
    require_int,
    require_kg,
    require_percent_bp,
    require_text,
)


def _ref(name: str, entity: str) -> FieldSpec:
    return FieldSpec(name, partial(require_int, minimum=1), reference=entity, cli_type=int)


def _status(choices: tuple[str, ...], default: str) -> FieldSpec:
    return FieldSpec(
        "status",
        partial(require_choice, choices=choices),
        required=False,
        default=default,
    )


LOAD_SPEC = EntitySpec(
    name="load",
    table="inbound_loads",
    fields=(
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        _ref("party_id", "party"),
        _ref("material_id", "material"),
        FieldSpec("gross_kg", require_kg, cli_type=int),
        FieldSpec("tare_kg", require_kg, cli_type=int),
        FieldSpec("net_kg", require_kg, required=False, default=0, cli_type=int),
        FieldSpec(
            "contamination_bp",
            require_percent_bp,
            required=False,
            default=0,
            cli_type=int,
        ),
        FieldSpec("arrived_on", require_date),
        _status(("received", "accepted", "rejected", "processed"), "received"),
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
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        _ref("material_id", "material"),
        FieldSpec(
            "line_id",
            partial(require_int, minimum=1),
            required=False,
            default=None,
            reference="line",
            cli_type=int,
        ),
        FieldSpec("weight_kg", require_kg, cli_type=int),
        FieldSpec(
            "contamination_bp",
            require_percent_bp,
            required=False,
            default=0,
            cli_type=int,
        ),
        _status(("stored", "reserved", "shipped", "rejected"), "stored"),
        FieldSpec(
            "grade",
            partial(require_choice, choices=("ungraded", "a", "b", "c", "reject")),
            required=False,
            default="ungraded",
        ),
        FieldSpec("produced_on", require_date),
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
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        _ref("party_id", "party"),
        _ref("material_id", "material"),
        FieldSpec("bale_count", require_int, required=False, default=0, cli_type=int),
        FieldSpec("total_kg", require_kg, required=False, default=0, cli_type=int),
        FieldSpec(
            "price_cents_per_tonne",
            require_cents,
            required=False,
            default=0,
            cli_type=int,
        ),
        FieldSpec("total_cents", require_cents, required=False, default=0, cli_type=int),
        FieldSpec("shipped_on", optional_text, required=False, default=""),
        _status(("draft", "confirmed", "dispatched", "delivered", "cancelled"), "draft"),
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
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        FieldSpec("name", require_text),
        FieldSpec(
            "kind",
            partial(
                require_choice,
                choices=("baler", "conveyor", "optical_sorter", "shredder", "loader", "other"),
            ),
        ),
        FieldSpec("installed_on", require_date),
        FieldSpec(
            "service_interval_days",
            partial(require_int, minimum=1),
            required=False,
            default=90,
            cli_type=int,
        ),
        FieldSpec("last_service_on", optional_text, required=False, default=""),
        _status(("operational", "maintenance", "out_of_service"), "operational"),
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
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        FieldSpec("title", require_text),
        FieldSpec(
            "severity",
            partial(require_choice, choices=("minor", "major", "critical")),
            required=False,
            default="minor",
        ),
        FieldSpec("reported_on", require_date),
        _status(("open", "investigating", "resolved", "closed"), "open"),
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
