"""Procurement supplier invoices: three-way matching, approval."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.procurement_pricing import match_decision
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_percent_bp


def order_lines(store: Store, registry: SpecRegistry, order_id: int) -> list[dict[str, object]]:
    return list_all_records(
        store, registry, "purchase-order-line", filters={"order_id": order_id}
    )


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
