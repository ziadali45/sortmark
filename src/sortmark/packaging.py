"""Packaging operations: receipts, FIFO issues, counts, returns.

Item balances move only through batch receipts, FIFO issues,
count reconciliation and supplier returns, each in one
transaction with its checks under the write lock. A batch that
empties depletes in the same commit as the issue that emptied
it, and an item's unit cost is the weighted average of what is
actually on the shelf. Reports live in
:mod:`sortmark.packaging_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.packaging_pallets import move_pallets as move_pallets
from sortmark.packaging_pallets import pallet_deposit_cents as pallet_deposit_cents
from sortmark.packaging_pallets import record_wrap_check as record_wrap_check
from sortmark.packaging_pallets import wrap_verdict as wrap_verdict
from sortmark.packaging_rules import count_variance as count_variance
from sortmark.packaging_rules import days_of_stock as days_of_stock
from sortmark.packaging_rules import label_yield_bp as label_yield_bp
from sortmark.packaging_rules import reorder_needed as reorder_needed
from sortmark.packaging_rules import stock_value_cents as stock_value_cents
from sortmark.packaging_rules import usage_per_bale_milli as usage_per_bale_milli
from sortmark.packaging_rules import waste_bp as waste_bp
from sortmark.packaging_rules import weighted_unit_cost_cents as weighted_unit_cost_cents
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def receive_packaging_batch(
    store: Store,
    registry: SpecRegistry,
    item_id: int,
    *,
    code: str,
    received_on: str,
    quantity: int,
    unit_cost_cents: int,
    party_id: int | None = None,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Receive a supplier batch onto an item's shelf balance."""
    require_date("received_on", received_on)
    require_positive("quantity", quantity)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < received_on:
            raise ValidationError("expires_on must not be before received_on")
    with store.transaction():
        item = get_record(store, registry, "packaging-item", item_id)
        if str(item["status"]) != "active":
            raise ConflictError(f"packaging item {item['code']} is {item['status']}")
        values: dict[str, object] = {
            "code": code,
            "item_id": item_id,
            "received_on": received_on,
            "quantity": quantity,
            "quantity_remaining": quantity,
            "unit_cost_cents": unit_cost_cents,
            "expires_on": expires_on,
        }
        if party_id is not None:
            values["party_id"] = party_id
        batch = create_record(store, registry, "packaging-batch", values, actor=actor)
        blended = weighted_unit_cost_cents(
            row_int(item, "on_hand"), row_int(item, "unit_cost_cents"), quantity, unit_cost_cents
        )
        updated = update_record(
            store,
            registry,
            "packaging-item",
            item_id,
            {"on_hand": row_int(item, "on_hand") + quantity, "unit_cost_cents": blended},
            actor=actor,
        )
    return {"batch": batch, "item": updated}


def issue_packaging(
    store: Store,
    registry: SpecRegistry,
    item_id: int,
    *,
    code: str,
    used_on: str,
    quantity: int,
    bales_produced: int = 0,
    waste_quantity: int = 0,
    material_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue packaging oldest-batch-first and record the usage.

    Batches deplete in receipt order; an issue the shelf cannot
    cover refuses whole rather than part-issuing, and the usage
    record, batch remainders and item balance land together.
    """
    require_date("used_on", used_on)
    require_positive("quantity", quantity)
    waste_bp(waste_quantity, quantity)
    with store.transaction():
        item = get_record(store, registry, "packaging-item", item_id)
        if str(item["status"]) != "active":
            raise ConflictError(f"packaging item {item['code']} is {item['status']}")
        if quantity > row_int(item, "on_hand"):
            raise ConflictError(
                f"item {item['code']} holds {item['on_hand']}, cannot issue {quantity}"
            )
        batches = list_all_records(store, registry, "packaging-batch", filters={"item_id": item_id})
        available = [batch for batch in batches if str(batch["status"]) == "available"]
        remaining = quantity
        allocations: list[dict[str, object]] = []
        for batch in available:
            if remaining == 0:
                break
            take = min(remaining, row_int(batch, "quantity_remaining"))
            if take == 0:
                continue
            left = row_int(batch, "quantity_remaining") - take
            update_record(
                store,
                registry,
                "packaging-batch",
                row_int(batch, "id"),
                {"quantity_remaining": left},
                actor=actor,
            )
            if left == 0:
                transition_record(
                    store,
                    registry,
                    "packaging-batch",
                    row_int(batch, "id"),
                    "depleted",
                    actor=actor,
                )
            allocations.append({"batch_code": str(batch["code"]), "quantity": take})
            remaining -= take
        if remaining:
            raise ConflictError(
                f"item {item['code']} batches cover {quantity - remaining} of {quantity}"
            )
        values: dict[str, object] = {
            "code": code,
            "item_id": item_id,
            "used_on": used_on,
            "quantity": quantity,
            "bales_produced": bales_produced,
            "waste_quantity": waste_quantity,
        }
        if material_id is not None:
            values["material_id"] = material_id
        usage = create_record(store, registry, "packaging-usage", values, actor=actor)
        updated = update_record(
            store,
            registry,
            "packaging-item",
            item_id,
            {"on_hand": row_int(item, "on_hand") - quantity},
            actor=actor,
        )
    return {"usage": usage, "item": updated, "allocations": allocations}


def reconcile_packaging_count(
    store: Store, registry: SpecRegistry, count_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reconcile a counting packaging count onto the item balance."""
    with store.transaction():
        count = get_record(store, registry, "packaging-count", count_id)
        if str(count["status"]) != "counting":
            raise ConflictError(f"count {count['code']} is {count['status']}, not counting")
        item = get_record(store, registry, "packaging-item", row_int(count, "item_id"))
        book = row_int(item, "on_hand")
        counted = row_int(count, "counted_quantity")
        variance = count_variance(book, counted)
        update_record(
            store,
            registry,
            "packaging-count",
            count_id,
            {"book_quantity": book, "variance": variance},
            actor=actor,
        )
        update_record(
            store,
            registry,
            "packaging-item",
            row_int(item, "id"),
            {"on_hand": counted},
            actor=actor,
        )
        reconciled = transition_record(
            store, registry, "packaging-count", count_id, "reconciled", actor=actor
        )
    return {"count": reconciled, "variance": variance}


def use_labels(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    labels_used: int,
    labels_void: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Record labels used and voided against an open label batch.

    Used plus void may never pass printed; a batch whose labels
    are all accounted for closes in the same transaction.
    """
    require_non_negative("labels_used", labels_used)
    require_non_negative("labels_void", labels_void)
    with store.transaction():
        batch = get_record(store, registry, "label-batch", batch_id)
        if str(batch["status"]) != "open":
            raise ConflictError(f"label batch {batch['code']} is {batch['status']}")
        used = row_int(batch, "labels_used") + labels_used
        void = row_int(batch, "labels_void") + labels_void
        printed = row_int(batch, "labels_printed")
        if used + void > printed:
            raise ConflictError(
                f"label batch {batch['code']} printed {printed}, cannot account {used + void}"
            )
        updated = update_record(
            store,
            registry,
            "label-batch",
            batch_id,
            {"labels_used": used, "labels_void": void},
            actor=actor,
        )
        if used + void == printed:
            updated = transition_record(
                store, registry, "label-batch", batch_id, "closed", actor=actor
            )
    return {"batch": updated, "yield_bp": label_yield_bp(used, printed)}


def credit_supplier_return(
    store: Store,
    registry: SpecRegistry,
    return_id: int,
    *,
    credit_cents: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Credit a collected supplier return and draw down the item.

    The returned quantity leaves the shelf balance only when the
    credit lands, so a raised-but-uncollected return still shows
    in stock.
    """
    require_non_negative("credit_cents", credit_cents)
    with store.transaction():
        ret = get_record(store, registry, "supplier-return", return_id)
        if str(ret["status"]) != "collected":
            raise ConflictError(f"supplier return {ret['code']} is {ret['status']}")
        item = get_record(store, registry, "packaging-item", row_int(ret, "item_id"))
        quantity = row_int(ret, "quantity")
        if quantity > row_int(item, "on_hand"):
            raise ConflictError(
                f"item {item['code']} holds {item['on_hand']}, cannot return {quantity}"
            )
        update_record(
            store,
            registry,
            "packaging-item",
            row_int(item, "id"),
            {"on_hand": row_int(item, "on_hand") - quantity},
            actor=actor,
        )
        update_record(
            store,
            registry,
            "supplier-return",
            return_id,
            {"credit_cents": credit_cents},
            actor=actor,
        )
        return transition_record(
            store, registry, "supplier-return", return_id, "credited", actor=actor
        )
