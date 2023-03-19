"""Invoice totals: tax in basis points, integer cents, half-up."""

from __future__ import annotations

from sortmark.money import bp_share_cents
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record


def tax_cents(amount_cents: int, tax_bp: int) -> int:
    return bp_share_cents(amount_cents, tax_bp)


def invoice_total_cents(amount_cents: int, tax_bp: int) -> int:
    return amount_cents + tax_cents(amount_cents, tax_bp)


def invoice_for_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    shipment_id: int,
    tax_bp: int,
    issued_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    shipment = get_record(store, registry, "shipment", shipment_id)
    amount = row_int(shipment, "total_cents")
    return create_record(
        store,
        registry,
        "invoice",
        {
            "code": code,
            "party_id": row_int(shipment, "party_id"),
            "shipment_id": shipment_id,
            "amount_cents": amount,
            "tax_bp": tax_bp,
            "total_cents": invoice_total_cents(amount, tax_bp),
            "issued_on": issued_on,
        },
        actor=actor,
    )


def retotal_invoice(
    store: Store, registry: SpecRegistry, invoice_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    invoice = get_record(store, registry, "invoice", invoice_id)
    total = invoice_total_cents(row_int(invoice, "amount_cents"), row_int(invoice, "tax_bp"))
    return update_record(
        store, registry, "invoice", invoice_id, {"total_cents": total}, actor=actor
    )
