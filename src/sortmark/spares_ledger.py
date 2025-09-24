"""Spare movement ledger and work-order parts costing.

Split from :mod:`sortmark.spares`, which re-exports these
names. Every stock movement is ledgered with its balance
after, so stock can be reconciled movement by movement.
"""

from __future__ import annotations

from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def record_movement(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    work_order_id: int | None,
    kind: str,
    qty_delta: int,
    balance_after: int,
    unit_cost_cents: int,
    occurred_on: str,
    reference: str = "",
    actor: str,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "spare_part_id": spare_part_id,
        "kind": kind,
        "qty_delta": qty_delta,
        "balance_after": balance_after,
        "unit_cost_cents": unit_cost_cents,
        "value_cents": qty_delta * unit_cost_cents,
        "reference": reference,
        "occurred_on": occurred_on,
    }
    if work_order_id is not None:
        values["work_order_id"] = work_order_id
    return create_record(store, registry, "spare-movement", values, actor=actor)


def work_order_parts_cents(store: Store, work_order_id: int) -> int:
    """Net parts cost from issued lines, after returns, in cents."""
    total = store.scalar(
        "SELECT COALESCE(SUM(line_cost_cents), 0) FROM work_order_parts WHERE work_order_id = ?",
        (work_order_id,),
    )
    return int(str(total))
