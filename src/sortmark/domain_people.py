"""People, access, shift and gate entity specs.

Roles carry their permission set as data: a comma-separated list
validated against :data:`PERMISSIONS` at write time, so granting a
new capability to a role is a record update, not a code change.
The wildcard ``*`` grants every permission.
"""

from __future__ import annotations

from functools import partial

from sortmark.errors import ValidationError
from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    int_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import optional_text, require_int, require_text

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


def minute_of_day_field(name: str) -> FieldSpec:
    """Minutes since midnight, 0..1439; overnight ends wrap in logic."""
    return FieldSpec(
        name,
        partial(require_int, minimum=0, maximum=1439),
        cli_type=int,
    )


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
    status_field="status",
    transitions={"active": ("retired",), "retired": ("active",)},
)

USER_SPEC = EntitySpec(
    name="user",
    table="users",
    fields=(
        code_field(),
        text_field("name"),
        FieldSpec("email", validate_email),
        ref_field("facility_id", "facility"),
        optional_text_field("job_title"),
        status_field(("invited", "active", "suspended", "deactivated"), "invited"),
    ),
    status_field="status",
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
        ref_field("facility_id", "facility"),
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
    status_field="status",
    transitions={
        "scheduled": ("confirmed", "cancelled"),
        "confirmed": ("completed", "no_show", "cancelled"),
        "completed": (),
        "cancelled": (),
        "no_show": (),
    },
)


def register_people(registry: SpecRegistry) -> None:
    for spec in (ROLE_SPEC, USER_SPEC, SHIFT_SPEC):
        registry.register(spec)
