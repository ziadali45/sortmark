"""Requisition lines, valuation and conversion to orders.

Split from :mod:`sortmark.procurement`, which re-exports
these names. Conversion runs in one transaction with its
checks under the write lock, so a refused conversion leaves
no half-copied lines behind.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.procurement_pricing import line_value_cents, order_totals
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp


def lines(
    store: Store, registry: SpecRegistry, entity: str, field: str, parent_id: int
) -> list[dict[str, object]]:
    return list_all_records(store, registry, entity, filters={field: parent_id})


def requisition_lines(
    store: Store, registry: SpecRegistry, requisition_id: int
) -> list[dict[str, object]]:
    return lines(store, registry, "requisition-line", "requisition_id", requisition_id)


def priced(lines_: list[dict[str, object]], quantity_field: str) -> list[tuple[int, int]]:
    return [(row_int(line, quantity_field), row_int(line, "unit_cost_cents")) for line in lines_]


def requisition_value_cents(store: Store, registry: SpecRegistry, requisition_id: int) -> int:
    """Exact priced value of a requisition's lines, in cents."""
    req_lines = requisition_lines(store, registry, requisition_id)
    return sum(line_value_cents(qty, unit) for qty, unit in priced(req_lines, "quantity"))


def convert_requisition(
    store: Store,
    registry: SpecRegistry,
    requisition_id: int,
    *,
    code: str,
    party_id: int,
    ordered_on: str,
    promised_on: str,
    tax_bp: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Convert an approved requisition into a priced draft order.

    Lines are copied with their quantities and unit costs, the
    order totals are priced from the copies, and the requisition
    moves to converted in the same transaction. A code clash on
    the order or any line rolls the whole conversion back.
    """
    require_date("ordered_on", ordered_on)
    require_date("promised_on", promised_on)
    if promised_on < ordered_on:
        raise ValidationError("promised_on must not be before ordered_on")
    require_percent_bp("tax_bp", tax_bp)
    with store.transaction():
        requisition = get_record(store, registry, "purchase-requisition", requisition_id)
        if str(requisition["status"]) != "approved":
            raise ConflictError(
                f"requisition {requisition['code']} is {requisition['status']}, not approved"
            )
        req_lines = requisition_lines(store, registry, requisition_id)
        if not req_lines:
            raise ConflictError(f"requisition {requisition['code']} has no lines to convert")
        totals = order_totals(priced(req_lines, "quantity"), tax_bp)
        order = create_record(
            store,
            registry,
            "purchase-order",
            {
                "code": code,
                "facility_id": row_int(requisition, "facility_id"),
                "party_id": party_id,
                "requisition_id": requisition_id,
                "ordered_on": ordered_on,
                "promised_on": promised_on,
                "subtotal_cents": totals.subtotal_cents,
                "tax_bp": tax_bp,
                "tax_cents": totals.tax_cents,
                "total_cents": totals.total_cents,
            },
            actor=actor,
        )
        created_lines = []
        for index, line in enumerate(req_lines, start=1):
            values: dict[str, object] = {
                "code": f"{code}-{index}",
                "order_id": row_int(order, "id"),
                "description": str(line["description"]),
                "quantity_ordered": row_int(line, "quantity"),
                "unit_cost_cents": row_int(line, "unit_cost_cents"),
            }
            if line["material_id"] is not None:
                values["material_id"] = row_int(line, "material_id")
            created_lines.append(
                create_record(store, registry, "purchase-order-line", values, actor=actor)
            )
        transition_record(
            store, registry, "purchase-requisition", requisition_id, "converted", actor=actor
        )
    return {"order": order, "lines": created_lines, "totals": totals}
