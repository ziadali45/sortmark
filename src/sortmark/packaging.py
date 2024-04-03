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
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def usage_per_bale_milli(quantity: int, bales_produced: int) -> int:
    """Packaging units per bale in thousandths, half-up."""
    require_non_negative("quantity", quantity)
    require_positive("bales_produced", bales_produced)
    return div_half_up(quantity * 1000, bales_produced)


def waste_bp(waste_quantity: int, quantity: int) -> int:
    """Wasted share of issued packaging in basis points."""
    require_non_negative("waste_quantity", waste_quantity)
    require_non_negative("quantity", quantity)
    if waste_quantity > quantity:
        raise ValidationError("waste_quantity cannot exceed quantity")
    if quantity == 0:
        return 0
    return ratio_bp(waste_quantity, quantity)


def weighted_unit_cost_cents(
    on_hand: int, current_cost_cents: int, received: int, received_cost_cents: int
) -> int:
    """Blended unit cost after a receipt, half-up to whole cents."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("current_cost_cents", current_cost_cents)
    require_positive("received", received)
    require_non_negative("received_cost_cents", received_cost_cents)
    total = on_hand + received
    return div_half_up(on_hand * current_cost_cents + received * received_cost_cents, total)


def stock_value_cents(on_hand: int, unit_cost_cents: int) -> int:
    """Shelf value of an item at its blended unit cost."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    return on_hand * unit_cost_cents


def reorder_needed(on_hand: int, reorder_level: int) -> bool:
    """Whether stock has fallen to the reorder level."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("reorder_level", reorder_level)
    return on_hand <= reorder_level


def days_of_stock(on_hand: int, used_quantity: int, period_days: int) -> int:
    """Whole days stock lasts at the period's usage rate, floored.

    Zero usage in the period means no measurable burn rate, so
    the answer is -1 rather than an invented horizon.
    """
    require_non_negative("on_hand", on_hand)
    require_non_negative("used_quantity", used_quantity)
    require_positive("period_days", period_days)
    if used_quantity == 0:
        return -1
    return on_hand * period_days // used_quantity


def label_yield_bp(labels_used: int, labels_printed: int) -> int:
    """Share of printed labels that reached a bale."""
    require_non_negative("labels_used", labels_used)
    require_non_negative("labels_printed", labels_printed)
    if labels_used > labels_printed:
        raise ValidationError("labels_used cannot exceed labels_printed")
    if labels_printed == 0:
        return 0
    return ratio_bp(labels_used, labels_printed)


def wrap_verdict(layers: int, required_layers: int, tension_bp: int) -> str:
    """Wrap check verdict from layers and film tension.

    Tension below 6000 bp is slack film however many layers were
    applied; both conditions must hold for a pass.
    """
    require_non_negative("layers", layers)
    require_non_negative("required_layers", required_layers)
    require_non_negative("tension_bp", tension_bp)
    if tension_bp > 10000:
        raise ValidationError("tension_bp cannot exceed 10000")
    if layers >= required_layers and tension_bp >= 6000:
        return "pass"
    return "fail"


def pallet_deposit_cents(on_hand: int, damaged: int, deposit_cents: int) -> int:
    """Deposit value held in a pallet pool, damaged excluded."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("damaged", damaged)
    require_non_negative("deposit_cents", deposit_cents)
    if damaged > on_hand:
        raise ValidationError("damaged cannot exceed on_hand")
    return (on_hand - damaged) * deposit_cents


def count_variance(book_quantity: int, counted_quantity: int) -> int:
    """Signed count variance: counted minus book."""
    require_non_negative("book_quantity", book_quantity)
    require_non_negative("counted_quantity", counted_quantity)
    return counted_quantity - book_quantity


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


def move_pallets(
    store: Store,
    registry: SpecRegistry,
    pool_id: int,
    *,
    direction: str,
    quantity: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Move pallets in, out, back or into the damaged pile."""
    if direction not in ("in", "out", "returned", "damaged"):
        raise ValidationError(f"unknown pallet direction {direction}")
    require_positive("quantity", quantity)
    with store.transaction():
        pool = get_record(store, registry, "pallet-pool", pool_id)
        if str(pool["status"]) != "active":
            raise ConflictError(f"pallet pool {pool['code']} is {pool['status']}")
        on_hand = row_int(pool, "on_hand")
        damaged = row_int(pool, "damaged")
        if direction in ("in", "returned"):
            on_hand += quantity
        elif direction == "out":
            if quantity > on_hand - damaged:
                raise ConflictError(
                    f"pool {pool['code']} has {on_hand - damaged} sound pallets, "
                    f"cannot send {quantity}"
                )
            on_hand -= quantity
        else:
            if damaged + quantity > on_hand:
                raise ConflictError(f"pool {pool['code']} cannot damage {quantity} pallets")
            damaged += quantity
        updated = update_record(
            store,
            registry,
            "pallet-pool",
            pool_id,
            {"on_hand": on_hand, "damaged": damaged},
            actor=actor,
        )
    return {
        "pool": updated,
        "deposit_cents": pallet_deposit_cents(on_hand, damaged, row_int(pool, "deposit_cents")),
    }


def record_wrap_check(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    checked_on: str,
    checker: str,
    layers: int,
    required_layers: int,
    tension_bp: int,
    bale_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a wrap check with its computed verdict stored."""
    require_date("checked_on", checked_on)
    verdict = wrap_verdict(layers, required_layers, tension_bp)
    values: dict[str, object] = {
        "code": code,
        "facility_id": facility_id,
        "checked_on": checked_on,
        "checker": checker,
        "layers": layers,
        "required_layers": required_layers,
        "tension_bp": tension_bp,
        "result": verdict,
    }
    if bale_id is not None:
        values["bale_id"] = bale_id
    with store.transaction():
        check = create_record(store, registry, "wrap-check", values, actor=actor)
    return {"check": check, "result": verdict}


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
