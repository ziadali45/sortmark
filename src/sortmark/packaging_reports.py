"""Packaging read models: stock, expiry, usage, yield, returns.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact quantities and cents in one pass. Days of
stock uses the usage recorded since a caller-given date, so the
burn rate is measured, never assumed.
"""

from __future__ import annotations

from sortmark.packaging import (
    days_of_stock,
    reorder_needed,
    stock_value_cents,
    usage_per_bale_milli,
    waste_bp,
)
from sortmark.records import row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date


def stock_levels(
    store: Store, registry: SpecRegistry, *, since: str, on_date: str
) -> list[dict[str, object]]:
    """Every active item with value, reorder flag and days of stock."""
    require_date("since", since)
    require_date("on_date", on_date)
    period_days = max(1, days_between("since", since, "on_date", on_date))
    used: dict[int, int] = {}
    usages = rows_by_status(store, registry, "packaging-usage", ("recorded", "verified"))
    for usage in usages:
        if since <= str(usage["used_on"]) <= on_date:
            item_id = row_int(usage, "item_id")
            used[item_id] = used.get(item_id, 0) + row_int(usage, "quantity")
    rows: list[dict[str, object]] = []
    for item in rows_by_status(store, registry, "packaging-item", ("active",)):
        on_hand = row_int(item, "on_hand")
        rows.append(
            {
                "item_id": row_int(item, "id"),
                "code": str(item["code"]),
                "label": str(item["label"]),
                "kind": str(item["kind"]),
                "unit": str(item["unit"]),
                "on_hand": on_hand,
                "reorder_level": row_int(item, "reorder_level"),
                "reorder": reorder_needed(on_hand, row_int(item, "reorder_level")),
                "unit_cost_cents": row_int(item, "unit_cost_cents"),
                "value_cents": stock_value_cents(on_hand, row_int(item, "unit_cost_cents")),
                "used_in_period": used.get(row_int(item, "id"), 0),
                "days_of_stock": days_of_stock(
                    on_hand, used.get(row_int(item, "id"), 0), period_days
                ),
            }
        )
    rows.sort(key=lambda row: (str(row["kind"]), str(row["code"])))
    return rows


def batch_expiry(store: Store, registry: SpecRegistry, *, on_date: str) -> list[dict[str, object]]:
    """Available batches with an expiry date, soonest first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    batches = rows_by_status(store, registry, "packaging-batch", ("available",))
    for batch in batches:
        expires_on = str(batch["expires_on"])
        if not expires_on:
            continue
        rows.append(
            {
                "batch_id": row_int(batch, "id"),
                "code": str(batch["code"]),
                "item_id": row_int(batch, "item_id"),
                "received_on": str(batch["received_on"]),
                "expires_on": expires_on,
                "days_to_expiry": days_between("on_date", on_date, "expires_on", expires_on),
                "quantity_remaining": row_int(batch, "quantity_remaining"),
                "value_cents": stock_value_cents(
                    row_int(batch, "quantity_remaining"), row_int(batch, "unit_cost_cents")
                ),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "days_to_expiry"), str(row["code"])))
    return rows


def usage_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Usage grouped by item: quantity, bales, waste and rate."""
    grouped: dict[int, dict[str, object]] = {}
    usages = rows_by_status(store, registry, "packaging-usage", ("recorded", "verified"))
    for usage in usages:
        item_id = row_int(usage, "item_id")
        entry = grouped.setdefault(
            item_id,
            {
                "item_id": item_id,
                "issues": 0,
                "quantity": 0,
                "bales_produced": 0,
                "waste_quantity": 0,
            },
        )
        entry["issues"] = row_int(entry, "issues") + 1
        entry["quantity"] = row_int(entry, "quantity") + row_int(usage, "quantity")
        entry["bales_produced"] = row_int(entry, "bales_produced") + row_int(
            usage, "bales_produced"
        )
        entry["waste_quantity"] = row_int(entry, "waste_quantity") + row_int(
            usage, "waste_quantity"
        )
    rows = list(grouped.values())
    for row in rows:
        bales = row_int(row, "bales_produced")
        row["per_bale_milli"] = (
            usage_per_bale_milli(row_int(row, "quantity"), bales) if bales else 0
        )
        row["waste_bp"] = waste_bp(row_int(row, "waste_quantity"), row_int(row, "quantity"))
    rows.sort(key=lambda row: row_int(row, "item_id"))
    return rows
