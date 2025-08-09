"""Packaging pallets and wrap checks."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record
from sortmark.validation import require_date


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
