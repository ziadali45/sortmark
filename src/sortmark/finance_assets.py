"""Fixed-asset depreciation and disposal operations.

Split from :mod:`sortmark.finance_ops`, which re-exports these
names. Each operation runs in one transaction through the
declared status transitions, with exact cents from
:mod:`sortmark.finance`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.finance import book_value_cents, depreciable_cents, depreciation_for_months
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def run_depreciation(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    asset_id: int,
    period_start: str,
    period_end: str,
    months: int = 1,
    actor: str = "cli",
) -> dict[str, object]:
    """Post one straight-line entry, atomically; reaching cost
    minus residual fully depreciates the asset in the same unit."""
    require_date("period_start", period_start)
    require_date("period_end", period_end)
    if period_end < period_start:
        raise ValidationError("period_end must not be before period_start")
    asset = get_record(store, registry, "fixed-asset", asset_id)
    if str(asset["status"]) != "in_service":
        raise ConflictError(f"fixed asset {asset['code']} is {asset['status']}, not in_service")
    life = row_int(asset, "useful_life_months")
    elapsed = row_int(asset, "months_depreciated")
    if elapsed >= life:
        raise ConflictError(f"fixed asset {asset['code']} has no life remaining")
    amount = depreciation_for_months(
        row_int(asset, "cost_cents"),
        row_int(asset, "residual_cents"),
        life,
        months_elapsed=elapsed,
        months=months,
    )
    accumulated = row_int(asset, "accumulated_cents") + amount
    months_after = min(life, elapsed + months)
    with store.transaction():
        entry = create_record(
            store,
            registry,
            "depreciation-entry",
            {
                "code": code,
                "asset_id": asset_id,
                "period_start": period_start,
                "period_end": period_end,
                "months": months_after - elapsed,
                "amount_cents": amount,
                "accumulated_after_cents": accumulated,
                "book_value_after_cents": book_value_cents(
                    row_int(asset, "cost_cents"), accumulated
                ),
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "fixed-asset",
            asset_id,
            {"accumulated_cents": accumulated, "months_depreciated": months_after},
            actor=actor,
        )
        if accumulated >= depreciable_cents(
            row_int(asset, "cost_cents"), row_int(asset, "residual_cents")
        ):
            transition_record(
                store, registry, "fixed-asset", asset_id, "fully_depreciated", actor=actor
            )
    return entry


def dispose_asset(
    store: Store,
    registry: SpecRegistry,
    asset_id: int,
    *,
    proceeds_cents: int,
    disposed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispose an asset; gain is proceeds minus book value."""
    _require_non_negative("proceeds_cents", proceeds_cents)
    require_date("disposed_on", disposed_on)
    asset = get_record(store, registry, "fixed-asset", asset_id)
    if str(asset["status"]) == "disposed":
        raise ConflictError(f"fixed asset {asset['code']} is already disposed")
    if disposed_on < str(asset["acquired_on"]):
        raise ValidationError("disposed_on must not be before acquired_on")
    book = book_value_cents(row_int(asset, "cost_cents"), row_int(asset, "accumulated_cents"))
    with store.transaction():
        update_record(
            store,
            registry,
            "fixed-asset",
            asset_id,
            {"disposal_proceeds_cents": proceeds_cents, "disposed_on": disposed_on},
            actor=actor,
        )
        disposed = transition_record(
            store, registry, "fixed-asset", asset_id, "disposed", actor=actor
        )
    return {
        "asset": disposed,
        "book_value_cents": book,
        "gain_loss_cents": proceeds_cents - book,
    }
