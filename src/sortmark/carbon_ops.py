"""Carbon operations: offsets, projects, verification, targets.

Split from :mod:`sortmark.carbon`, which keeps activity
recording and inventory closing and re-exports these
operations, so existing importers are unchanged. Checks and
writes share one transaction, as in the activity path, so a
credit balance, project saving, verification opinion or
target outcome can never be stored half-applied.
"""

from __future__ import annotations

from sortmark.carbon_rules import credit_cost_cents, credit_standing
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "purchase_offset_credit",
]


def _record_in_status(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    allowed: tuple[str, ...],
    noun: str,
) -> dict[str, object]:
    """Fetch a record, refusing when its status forbids the operation."""
    record = get_record(store, registry, entity, record_id)
    if str(record["status"]) not in allowed:
        raise ConflictError(f"{noun} {record['code']} is {record['status']}")
    return record


def _restate_credit(
    store: Store,
    registry: SpecRegistry,
    credit: dict[str, object],
    retired_kg: int,
    *,
    actor: str,
) -> dict[str, object]:
    """Store a credit's retired total and move its standing to match.

    Expired and cancelled credits keep their standing; only
    their arithmetic is restated.
    """
    credit_id = row_int(credit, "id")
    update_record(
        store, registry, "offset-credit", credit_id, {"retired_kg": retired_kg}, actor=actor
    )
    standing = credit_standing(row_int(credit, "quantity_kg"), retired_kg)
    live = ("held", "partially_retired", "fully_retired")
    if str(credit["status"]) in live and standing != str(credit["status"]):
        return transition_record(store, registry, "offset-credit", credit_id, standing, actor=actor)
    return get_record(store, registry, "offset-credit", credit_id)


def purchase_offset_credit(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    registry_name: str,
    vintage_year: int,
    quantity_kg: int,
    price_cents_per_tonne: int,
    purchased_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Buy an offset credit, pricing the whole quantity in cents.

    The total cost is computed from quantity and per-tonne
    price at purchase and stored, so later price moves never
    restate what the credit cost. An expiry before purchase is
    refused rather than stored as a dead credit.
    """
    require_date("purchased_on", purchased_on)
    require_positive("quantity_kg", quantity_kg)
    require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < purchased_on:
            raise ValidationError("expires_on must not be before purchased_on")
    total_cost = credit_cost_cents(quantity_kg, price_cents_per_tonne)
    credit = create_record(
        store,
        registry,
        "offset-credit",
        {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "registry": registry_name,
            "vintage_year": vintage_year,
            "quantity_kg": quantity_kg,
            "retired_kg": 0,
            "price_cents_per_tonne": price_cents_per_tonne,
            "total_cost_cents": total_cost,
            "purchased_on": purchased_on,
            "expires_on": expires_on,
        },
        actor=actor,
    )
    return {"credit": credit, "total_cost_cents": total_cost, "balance_kg": quantity_kg}
