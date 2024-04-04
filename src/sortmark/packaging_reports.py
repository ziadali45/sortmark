"""Packaging read models: stock, expiry, usage, yield, returns.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact quantities and cents in one pass. Days of
stock uses the usage recorded since a caller-given date, so the
burn rate is measured, never assumed.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.packaging import (
    days_of_stock,
    label_yield_bp,
    pallet_deposit_cents,
    reorder_needed,
    stock_value_cents,
    usage_per_bale_milli,
    waste_bp,
)
from sortmark.records import list_all_records, row_int, rows_by_status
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


def label_yield_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Label yield grouped by material."""
    grouped: dict[int, dict[str, object]] = {}
    for batch in list_all_records(store, registry, "label-batch"):
        material_id = row_int(batch, "material_id")
        entry = grouped.setdefault(
            material_id,
            {"material_id": material_id, "batches": 0, "printed": 0, "used": 0, "void": 0},
        )
        entry["batches"] = row_int(entry, "batches") + 1
        entry["printed"] = row_int(entry, "printed") + row_int(batch, "labels_printed")
        entry["used"] = row_int(entry, "used") + row_int(batch, "labels_used")
        entry["void"] = row_int(entry, "void") + row_int(batch, "labels_void")
    rows = list(grouped.values())
    for row in rows:
        row["yield_bp"] = label_yield_bp(row_int(row, "used"), row_int(row, "printed"))
    rows.sort(key=lambda row: row_int(row, "material_id"))
    return rows


def pallet_pool_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Active pallet pools with sound stock and deposit value."""
    rows: list[dict[str, object]] = []
    for pool in rows_by_status(store, registry, "pallet-pool", ("active",)):
        on_hand = row_int(pool, "on_hand")
        damaged = row_int(pool, "damaged")
        rows.append(
            {
                "pool_id": row_int(pool, "id"),
                "code": str(pool["code"]),
                "label": str(pool["label"]),
                "on_hand": on_hand,
                "damaged": damaged,
                "sound": on_hand - damaged,
                "deposit_cents": pallet_deposit_cents(
                    on_hand, damaged, row_int(pool, "deposit_cents")
                ),
            }
        )
    rows.sort(key=lambda row: str(row["code"]))
    return rows


def wrap_check_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Wrap check pass rate grouped by facility."""
    grouped: dict[int, dict[str, object]] = {}
    checks = rows_by_status(store, registry, "wrap-check", ("recorded", "verified"))
    for check in checks:
        facility_id = row_int(check, "facility_id")
        entry = grouped.setdefault(
            facility_id, {"facility_id": facility_id, "checks": 0, "passed": 0, "failed": 0}
        )
        entry["checks"] = row_int(entry, "checks") + 1
        key = "passed" if str(check["result"]) == "pass" else "failed"
        entry[key] = row_int(entry, key) + 1
    rows = list(grouped.values())
    for row in rows:
        row["pass_bp"] = ratio_bp(row_int(row, "passed"), row_int(row, "checks"))
    rows.sort(key=lambda row: row_int(row, "facility_id"))
    return rows


def supplier_return_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Supplier returns grouped by party with credited totals."""
    grouped: dict[int, dict[str, object]] = {}
    for ret in list_all_records(store, registry, "supplier-return"):
        party_id = row_int(ret, "party_id")
        entry = grouped.setdefault(
            party_id,
            {"party_id": party_id, "returns": 0, "quantity": 0, "credited_cents": 0, "open": 0},
        )
        entry["returns"] = row_int(entry, "returns") + 1
        entry["quantity"] = row_int(entry, "quantity") + row_int(ret, "quantity")
        if str(ret["status"]) == "credited":
            entry["credited_cents"] = row_int(entry, "credited_cents") + row_int(
                ret, "credit_cents"
            )
        if str(ret["status"]) in ("raised", "collected"):
            entry["open"] = row_int(entry, "open") + 1
    rows = list(grouped.values())
    rows.sort(key=lambda row: row_int(row, "party_id"))
    return rows


def packaging_report(
    store: Store, registry: SpecRegistry, *, since: str, on_date: str
) -> dict[str, object]:
    """Combined packaging report for a usage period."""
    stock = stock_levels(store, registry, since=since, on_date=on_date)
    return {
        "since": since,
        "on_date": on_date,
        "stock": stock,
        "reorder_items": sum(1 for item in stock if item["reorder"]),
        "stock_value_cents": sum(row_int(item, "value_cents") for item in stock),
        "batch_expiry": batch_expiry(store, registry, on_date=on_date),
        "usage": usage_summary(store, registry),
        "label_yield": label_yield_summary(store, registry),
        "pallet_pools": pallet_pool_summary(store, registry),
        "wrap_checks": wrap_check_summary(store, registry),
        "supplier_returns": supplier_return_summary(store, registry),
    }
