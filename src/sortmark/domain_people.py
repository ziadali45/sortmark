"""People, access, shift and gate entity specs.

Roles carry their permission set as data: a comma-separated list
validated against :data:`PERMISSIONS` at write time, so granting a
new capability to a role is a record update, not a code change.
The wildcard ``*`` grants every permission.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    minute_of_day_field,
    optional_facility_ref,
    optional_party_ref,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import optional_text, require_text

PERMISSIONS = (
    "user.admin",
    "shift.roster",
    "shift.approve",
    "gate.issue",
    "gate.revoke",
    "vehicle.checkin",
    "visitor.signin",
    "load.accept",
    "bale.grade",
    "shipment.dispatch",
    "invoice.issue",
    "commercial.write",
    "residue.write",
    "env.write",
    "maintenance.write",
    "quality.write",
    "safety.write",
    "lab.write",
    "contract.write",
    "energy.write",
    "finance.write",
    "services.write",
    "planning.write",
    "procurement.write",
    "fleet.write",
    "warehouse.write",
    "fire.write",
    "packaging.write",
    "collections.write",
    "compliance.write",
    "water.write",
    "organics.write",
    "residual.write",
    "carbon.write",
    "textiles.write",
    "glass.write",
    "metals.write",
    "plastics.write",
    "paper.write",
    "ewaste.write",
    "tyres.write",
    "timber.write",
    "rdf.write",
    "record.read",
    "record.write",
    "data.admin",
    "report.view",
    "*",
)

SHIFT_KINDS = ("early", "late", "night")
PASS_PURPOSES = ("delivery", "collection", "maintenance", "inspection", "visitor")
VEHICLE_KINDS = ("artic", "rigid", "van", "skip_loader", "tanker", "forklift")


def validate_permissions(field: str, value: object) -> str:
    """Clean a comma-separated permission list stored on a role."""
    text = optional_text(field, value, max_len=500)
    tokens = [token.strip() for token in text.split(",") if token.strip()]
    unknown = [token for token in tokens if token not in PERMISSIONS]
    if unknown:
        raise ValidationError(
            f"{field} has unknown permission(s): {', '.join(sorted(set(unknown)))}"
        )
    deduped = list(dict.fromkeys(tokens))
    return ",".join(deduped)


def validate_email(field: str, value: object) -> str:
    text = require_text(field, value, max_len=200).lower()
    local, sep, domain = text.partition("@")
    if not sep or not local or "." not in domain or domain.startswith("."):
        raise ValidationError(f"{field} must be an email address")
    return text


ROLE_SPEC = EntitySpec(
    name="role",
    table="roles",
    fields=(
        code_field(),
        text_field("name"),
        optional_text_field("description"),
        FieldSpec("permissions", validate_permissions, required=False, default=""),
        status_field(("active", "retired"), "active"),
    ),
    transitions={"active": ("retired",), "retired": ("active",)},
)

USER_SPEC = EntitySpec(
    name="user",
    table="users",
    fields=(
        code_field(),
        text_field("name"),
        FieldSpec("email", validate_email),
        facility_ref(),
        optional_text_field("job_title"),
        status_field(("invited", "active", "suspended", "deactivated"), "invited"),
    ),
    transitions={
        "invited": ("active", "deactivated"),
        "active": ("suspended", "deactivated"),
        "suspended": ("active", "deactivated"),
        "deactivated": ("invited",),
    },
)

SHIFT_SPEC = EntitySpec(
    name="shift",
    table="shifts",
    fields=(
        code_field(),
        ref_field("user_id", "user"),
        facility_ref(),
        optional_ref_field("line_id", "line"),
        date_field("shift_date"),
        minute_of_day_field("start_minute"),
        minute_of_day_field("end_minute"),
        int_field("break_minutes", minimum=0, default=0),
        choice_field("kind", SHIFT_KINDS, default="early"),
        status_field(
            ("scheduled", "confirmed", "completed", "cancelled", "no_show"),
            "scheduled",
        ),
    ),
    transitions={
        "scheduled": ("confirmed", "cancelled"),
        "confirmed": ("completed", "no_show", "cancelled"),
        "completed": (),
        "cancelled": (),
        "no_show": (),
    },
)


GATE_PASS_SPEC = EntitySpec(
    name="gate-pass",
    table="gate_passes",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        optional_ref_field("user_id", "user"),
        text_field("holder_name"),
        choice_field("purpose", PASS_PURPOSES),
        date_field("valid_from"),
        date_field("valid_to"),
        status_field(("draft", "issued", "expired", "revoked"), "draft"),
    ),
    transitions={
        "draft": ("issued", "revoked"),
        "issued": ("expired", "revoked"),
        "expired": (),
        "revoked": (),
    },
)

VEHICLE_SPEC = EntitySpec(
    name="vehicle",
    table="vehicles",
    fields=(
        code_field(),
        optional_party_ref(),
        optional_facility_ref(),
        choice_field("kind", VEHICLE_KINDS),
        kg_field("capacity_kg"),
        kg_field("tare_kg", default=0),
        kg_field("last_gross_kg", default=0),
        kg_field("last_payload_kg", default=0),
        optional_text_field("checked_in_at"),
        optional_text_field("checked_out_at"),
        status_field(("off_site", "on_site"), "off_site"),
    ),
    transitions={"off_site": ("on_site",), "on_site": ("off_site",)},
)

VISITOR_SPEC = EntitySpec(
    name="visitor",
    table="visitors",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("host_user_id", "user"),
        text_field("name"),
        optional_text_field("company"),
        optional_text_field("purpose"),
        optional_text_field("signed_in_at"),
        optional_text_field("signed_out_at"),
        status_field(("expected", "signed_in", "signed_out"), "expected"),
    ),
    transitions={
        "expected": ("signed_in",),
        "signed_in": ("signed_out",),
        "signed_out": (),
    },
)

PEOPLE_SPECS = (
    ROLE_SPEC,
    USER_SPEC,
    SHIFT_SPEC,
    GATE_PASS_SPEC,
    VEHICLE_SPEC,
    VISITOR_SPEC,
)


def register_people(registry: SpecRegistry) -> None:
    for spec in PEOPLE_SPECS:
        registry.register(spec)
