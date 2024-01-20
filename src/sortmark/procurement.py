"""Procurement operations: pricing, conversion, receipts, matching.

Every figure is exact integer arithmetic: line values are quantity
times unit cents, tax is a basis-point share rounded half-up once
on the subtotal, and a three-way match compares invoiced cents
against received value with a basis-point tolerance on the received
figure. Multi-step operations run in one transaction with their
checks under the write lock, so a refused conversion, receipt or
match leaves no half-copied lines or half-moved statuses behind.
Reports live in :mod:`sortmark.procurement_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import bp_share_cents, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_percent_bp


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def line_value_cents(quantity: int, unit_cost_cents: int) -> int:
    """Exact value of one priced line, in cents."""
    _require_positive("quantity", quantity)
    _require_non_negative("unit_cost_cents", unit_cost_cents)
    return quantity * unit_cost_cents


@dataclass(frozen=True)
class OrderTotals:
    """Priced order: subtotal, tax and gross total in cents."""

    subtotal_cents: int
    tax_cents: int
    total_cents: int
    line_count: int


def order_totals(lines: list[tuple[int, int]], tax_bp: int) -> OrderTotals:
    """Totals for (quantity, unit cents) lines at a tax rate.

    Tax is charged once on the subtotal, half-up, never per line,
    so the order total reproduces from the lines exactly.
    """
    require_percent_bp("tax_bp", tax_bp)
    subtotal = sum(line_value_cents(quantity, unit) for quantity, unit in lines)
    tax = bp_share_cents(subtotal, tax_bp)
    return OrderTotals(subtotal, tax, subtotal + tax, len(lines))


# Approval tiers in cents: at or below the limit, that tier may
# approve; above the top limit the board tier is required.
APPROVAL_TIERS = (
    (50_000, "supervisor"),
    (250_000, "manager"),
    (1_000_000, "director"),
)


def approval_tier(amount_cents: int) -> str:
    """Smallest approval tier allowed to approve an amount."""
    _require_non_negative("amount_cents", amount_cents)
    for limit, tier in APPROVAL_TIERS:
        if amount_cents <= limit:
            return tier
    return "board"


def fill_bp(quantity_received: int, quantity_ordered: int) -> int:
    """Received share of an ordered quantity, floored in bp."""
    _require_non_negative("quantity_received", quantity_received)
    _require_positive("quantity_ordered", quantity_ordered)
    if quantity_received > quantity_ordered:
        raise ValidationError("quantity_received cannot exceed quantity_ordered")
    return ratio_bp(quantity_received, quantity_ordered)


@dataclass(frozen=True)
class MatchDecision:
    """Three-way match outcome for one supplier invoice."""

    invoiced_cents: int
    received_value_cents: int
    variance_cents: int
    tolerance_cents: int
    within_tolerance: bool


def match_decision(
    *, invoiced_cents: int, received_value_cents: int, tolerance_bp: int
) -> MatchDecision:
    """Compare invoiced cents with received value within tolerance.

    Variance is invoiced minus received, signed so an over-billing
    is positive. Tolerance is a basis-point share of received
    value, half-up; an invoice against nothing received tolerates
    only an exact zero.
    """
    _require_non_negative("invoiced_cents", invoiced_cents)
    _require_non_negative("received_value_cents", received_value_cents)
    require_percent_bp("tolerance_bp", tolerance_bp)
    variance = invoiced_cents - received_value_cents
    tolerance = div_half_up(received_value_cents * tolerance_bp, 10_000)
    return MatchDecision(
        invoiced_cents=invoiced_cents,
        received_value_cents=received_value_cents,
        variance_cents=variance,
        tolerance_cents=tolerance,
        within_tolerance=abs(variance) <= tolerance,
    )


def _lines(
    store: Store, registry: SpecRegistry, entity: str, field: str, parent_id: int
) -> list[dict[str, object]]:
    return list_all_records(store, registry, entity, filters={field: parent_id})


def requisition_lines(
    store: Store, registry: SpecRegistry, requisition_id: int
) -> list[dict[str, object]]:
    return _lines(store, registry, "requisition-line", "requisition_id", requisition_id)


def order_lines(store: Store, registry: SpecRegistry, order_id: int) -> list[dict[str, object]]:
    return _lines(store, registry, "purchase-order-line", "order_id", order_id)


def _priced(lines: list[dict[str, object]], quantity_field: str) -> list[tuple[int, int]]:
    return [(row_int(line, quantity_field), row_int(line, "unit_cost_cents")) for line in lines]


def requisition_value_cents(store: Store, registry: SpecRegistry, requisition_id: int) -> int:
    """Exact priced value of a requisition's lines, in cents."""
    lines = requisition_lines(store, registry, requisition_id)
    return sum(line_value_cents(qty, unit) for qty, unit in _priced(lines, "quantity"))


def submit_requisition(
    store: Store, registry: SpecRegistry, requisition_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Submit a draft requisition that has at least one priced line.

    The stored estimate is replaced by the exact line value, so
    approval is judged on priced lines, not a guessed estimate.
    """
    with store.transaction():
        requisition = get_record(store, registry, "purchase-requisition", requisition_id)
        if str(requisition["status"]) != "draft":
            raise ConflictError(
                f"requisition {requisition['code']} is {requisition['status']}, not draft"
            )
        value = requisition_value_cents(store, registry, requisition_id)
        if value <= 0:
            raise ConflictError(f"requisition {requisition['code']} has no priced lines")
        update_record(
            store,
            registry,
            "purchase-requisition",
            requisition_id,
            {"estimated_cents": value},
            actor=actor,
        )
        return transition_record(
            store, registry, "purchase-requisition", requisition_id, "submitted", actor=actor
        )


def approve_requisition(
    store: Store, registry: SpecRegistry, requisition_id: int, *, tier: str, actor: str = "cli"
) -> dict[str, object]:
    """Approve a submitted requisition at a sufficient tier.

    The approving tier must reach the tier the priced value
    requires; a supervisor cannot approve a director-value buy.
    """
    tiers = [name for _, name in APPROVAL_TIERS] + ["board"]
    if tier not in tiers:
        raise ValidationError(f"tier must be one of {', '.join(tiers)}")
    with store.transaction():
        requisition = get_record(store, registry, "purchase-requisition", requisition_id)
        if str(requisition["status"]) != "submitted":
            raise ConflictError(
                f"requisition {requisition['code']} is {requisition['status']}, not submitted"
            )
        required = approval_tier(row_int(requisition, "estimated_cents"))
        if tiers.index(tier) < tiers.index(required):
            raise ConflictError(
                f"requisition {requisition['code']} needs {required} approval, not {tier}"
            )
        return transition_record(
            store, registry, "purchase-requisition", requisition_id, "approved", actor=actor
        )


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
        lines = requisition_lines(store, registry, requisition_id)
        if not lines:
            raise ConflictError(f"requisition {requisition['code']} has no lines to convert")
        totals = order_totals(_priced(lines, "quantity"), tax_bp)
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
        for index, line in enumerate(lines, start=1):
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


def price_order(
    store: Store, registry: SpecRegistry, order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reprice a draft order from its lines at its stored tax rate."""
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) != "draft":
            raise ConflictError(f"order {order['code']} is {order['status']}, not draft")
        lines = order_lines(store, registry, order_id)
        totals = order_totals(_priced(lines, "quantity_ordered"), row_int(order, "tax_bp"))
        return update_record(
            store,
            registry,
            "purchase-order",
            order_id,
            {
                "subtotal_cents": totals.subtotal_cents,
                "tax_cents": totals.tax_cents,
                "total_cents": totals.total_cents,
            },
            actor=actor,
        )


def send_order(
    store: Store, registry: SpecRegistry, order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Send a priced draft order; an unpriced order cannot go out."""
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) != "draft":
            raise ConflictError(f"order {order['code']} is {order['status']}, not draft")
        if row_int(order, "total_cents") <= 0 or not order_lines(store, registry, order_id):
            raise ConflictError(f"order {order['code']} has no priced lines to send")
        return transition_record(store, registry, "purchase-order", order_id, "sent", actor=actor)


def receive_goods(
    store: Store,
    registry: SpecRegistry,
    order_id: int,
    *,
    code: str,
    received_on: str,
    receiver: str,
    deliveries: list[tuple[int, int, int]],
    delivery_ref: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Post a goods receipt against a sent order, atomically.

    ``deliveries`` holds (order line id, quantity received,
    quantity rejected) per line. Cumulative received can never
    exceed ordered; rejected units are recorded but do not fill
    the order. The order moves to partially_received or received
    by its exact fill, and any refusal rolls the receipt back.
    """
    require_date("received_on", received_on)
    if not deliveries:
        raise ValidationError("deliveries must name at least one order line")
    seen: set[int] = set()
    for line_id, received, rejected in deliveries:
        if line_id in seen:
            raise ValidationError(f"order line {line_id} appears twice in one receipt")
        seen.add(line_id)
        _require_non_negative("quantity_received", received)
        _require_non_negative("quantity_rejected", rejected)
        if received == 0 and rejected == 0:
            raise ValidationError(f"order line {line_id} delivers nothing")
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) not in ("sent", "acknowledged", "partially_received"):
            raise ConflictError(f"order {order['code']} is {order['status']}, not receivable")
        lines = {row_int(line, "id"): line for line in order_lines(store, registry, order_id)}
        for line_id, received, _rejected in deliveries:
            if line_id not in lines:
                raise ValidationError(f"order line {line_id} is not on order {order['code']}")
            line = lines[line_id]
            if row_int(line, "quantity_received") + received > row_int(line, "quantity_ordered"):
                raise ConflictError(
                    f"receipt over-delivers line {line['code']}: "
                    f"{row_int(line, 'quantity_received')} already received of "
                    f"{row_int(line, 'quantity_ordered')} ordered"
                )
        receipt = create_record(
            store,
            registry,
            "goods-receipt",
            {
                "code": code,
                "order_id": order_id,
                "received_on": received_on,
                "receiver": receiver,
                "delivery_ref": delivery_ref,
            },
            actor=actor,
        )
        total_received = 0
        total_rejected = 0
        received_value = 0
        for index, (line_id, received, rejected) in enumerate(deliveries, start=1):
            line = lines[line_id]
            create_record(
                store,
                registry,
                "receipt-line",
                {
                    "code": f"{code}-{index}",
                    "receipt_id": row_int(receipt, "id"),
                    "order_line_id": line_id,
                    "quantity_received": received,
                    "quantity_rejected": rejected,
                    "unit_cost_cents": row_int(line, "unit_cost_cents"),
                },
                actor=actor,
            )
            update_record(
                store,
                registry,
                "purchase-order-line",
                line_id,
                {"quantity_received": row_int(line, "quantity_received") + received},
                actor=actor,
            )
            total_received += received
            total_rejected += rejected
            received_value += received * row_int(line, "unit_cost_cents")
        update_record(
            store,
            registry,
            "goods-receipt",
            row_int(receipt, "id"),
            {
                "quantity_received": total_received,
                "quantity_rejected": total_rejected,
                "received_value_cents": received_value,
            },
            actor=actor,
        )
        posted = transition_record(
            store, registry, "goods-receipt", row_int(receipt, "id"), "posted", actor=actor
        )
        refreshed = order_lines(store, registry, order_id)
        ordered_total = sum(row_int(line, "quantity_ordered") for line in refreshed)
        received_total = sum(row_int(line, "quantity_received") for line in refreshed)
        target = "received" if received_total == ordered_total else "partially_received"
        if target != str(order["status"]):
            order = transition_record(
                store, registry, "purchase-order", order_id, target, actor=actor
            )
    return {"receipt": posted, "order": order, "fill_bp": fill_bp(received_total, ordered_total)}


def received_value_cents(store: Store, registry: SpecRegistry, order_id: int) -> int:
    """Value of everything received on an order at ordered prices."""
    return sum(
        row_int(line, "quantity_received") * row_int(line, "unit_cost_cents")
        for line in order_lines(store, registry, order_id)
    )


def match_supplier_invoice(
    store: Store,
    registry: SpecRegistry,
    invoice_id: int,
    *,
    code: str,
    matched_on: str,
    tolerance_bp: int = 100,
    actor: str = "cli",
) -> dict[str, object]:
    """Three-way match a supplier invoice against received value.

    The invoiced figure compared is amount minus tax, against the
    value received on the linked order at ordered prices. Within
    tolerance the match and invoice move to matched and the
    invoice records the matched cents; outside it both land in
    exception/disputed with the exact signed variance stored.
    """
    require_date("matched_on", matched_on)
    require_percent_bp("tolerance_bp", tolerance_bp)
    with store.transaction():
        invoice = get_record(store, registry, "supplier-invoice", invoice_id)
        if str(invoice["status"]) not in ("received", "disputed"):
            raise ConflictError(
                f"supplier invoice {invoice['code']} is {invoice['status']}, not matchable"
            )
        if invoice["order_id"] is None:
            raise ConflictError(f"supplier invoice {invoice['code']} has no purchase order")
        order_id = row_int(invoice, "order_id")
        order = get_record(store, registry, "purchase-order", order_id)
        if row_int(order, "party_id") != row_int(invoice, "party_id"):
            raise ConflictError("supplier invoice and order belong to different parties")
        invoiced = row_int(invoice, "amount_cents") - row_int(invoice, "tax_cents")
        if invoiced < 0:
            raise ValidationError("tax_cents cannot exceed amount_cents")
        decision = match_decision(
            invoiced_cents=invoiced,
            received_value_cents=received_value_cents(store, registry, order_id),
            tolerance_bp=tolerance_bp,
        )
        match = create_record(
            store,
            registry,
            "invoice-match",
            {
                "code": code,
                "invoice_id": invoice_id,
                "order_id": order_id,
                "invoiced_cents": decision.invoiced_cents,
                "received_value_cents": decision.received_value_cents,
                "variance_cents": decision.variance_cents,
                "tolerance_bp": tolerance_bp,
                "matched_on": matched_on,
            },
            actor=actor,
        )
        match_target = "matched" if decision.within_tolerance else "exception"
        match = transition_record(
            store, registry, "invoice-match", row_int(match, "id"), match_target, actor=actor
        )
        if decision.within_tolerance:
            update_record(
                store,
                registry,
                "supplier-invoice",
                invoice_id,
                {"matched_cents": decision.invoiced_cents},
                actor=actor,
            )
            invoice = transition_record(
                store, registry, "supplier-invoice", invoice_id, "matched", actor=actor
            )
        elif str(invoice["status"]) != "disputed":
            invoice = transition_record(
                store, registry, "supplier-invoice", invoice_id, "disputed", actor=actor
            )
    return {"match": match, "invoice": invoice, "decision": decision}


def approve_supplier_invoice(
    store: Store, registry: SpecRegistry, invoice_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a matched supplier invoice for payment."""
    with store.transaction():
        invoice = get_record(store, registry, "supplier-invoice", invoice_id)
        if str(invoice["status"]) != "matched":
            raise ConflictError(
                f"supplier invoice {invoice['code']} is {invoice['status']}, not matched"
            )
        return transition_record(
            store, registry, "supplier-invoice", invoice_id, "approved", actor=actor
        )
