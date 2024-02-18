"""Warehouse operations: movements, surveys, counts, holds, slots.

Bay balances move only through recorded movements, survey
adjustments and count reconciliation, each in one transaction
with its checks under the write lock. Stockpile weight is volume
times bulk density rounded half-up once; count variance is signed
kilograms valued at a per-tonne price, half away from zero, so a
short count reports negative cents rather than hiding the loss.
Reports live in :mod:`sortmark.warehouse_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def pile_kg(volume_m3_x10: int, density_kg_per_m3: int) -> int:
    """Estimated stockpile weight from surveyed volume and density."""
    _require_non_negative("volume_m3_x10", volume_m3_x10)
    _require_positive("density_kg_per_m3", density_kg_per_m3)
    return div_half_up(volume_m3_x10 * density_kg_per_m3, 10)


def bay_free_kg(capacity_kg: int, current_kg: int) -> int:
    """Free capacity left in a bay, in kilograms."""
    _require_positive("capacity_kg", capacity_kg)
    _require_non_negative("current_kg", current_kg)
    if current_kg > capacity_kg:
        raise ValidationError("current_kg cannot exceed capacity_kg")
    return capacity_kg - current_kg


def bay_utilisation_bp(capacity_kg: int, current_kg: int) -> int:
    """Bay fill share in basis points, floored."""
    bay_free_kg(capacity_kg, current_kg)
    return ratio_bp(current_kg, capacity_kg)


@dataclass(frozen=True)
class CountVariance:
    """One counted bay against its book figure."""

    book_kg: int
    counted_kg: int
    variance_kg: int
    variance_bp: int
    variance_cents: int


def count_variance(
    *, book_kg: int, counted_kg: int, unit_value_cents_per_tonne: int
) -> CountVariance:
    """Signed count variance in kg, bp of book, and cents.

    The basis-point figure floors toward the book value's
    magnitude for a short count by using the signed ratio, and
    cents round half away from zero through ``div_half_up``.
    """
    _require_non_negative("book_kg", book_kg)
    _require_non_negative("counted_kg", counted_kg)
    _require_non_negative("unit_value_cents_per_tonne", unit_value_cents_per_tonne)
    variance = counted_kg - book_kg
    variance_bp = variance * 10_000 // book_kg if book_kg else 0
    variance_cents = div_half_up(variance * unit_value_cents_per_tonne, 1000)
    return CountVariance(book_kg, counted_kg, variance, variance_bp, variance_cents)


def slot_end_minute(start_minute: int, duration_minutes: int) -> int:
    """Minute of day a loading slot ends, capped at midnight."""
    if isinstance(start_minute, bool) or not 0 <= start_minute <= 1439:
        raise ValidationError("start_minute must be between 0 and 1439")
    _require_positive("duration_minutes", duration_minutes)
    return min(1440, start_minute + duration_minutes)


def slots_overlap(
    first_start: int, first_duration: int, second_start: int, second_duration: int
) -> bool:
    """Whether two loading slots on one bay overlap in time."""
    first_end = slot_end_minute(first_start, first_duration)
    second_end = slot_end_minute(second_start, second_duration)
    return first_start < second_end and second_start < first_end


def _bay_balance_after(bay: dict[str, object], delta_kg: int) -> int:
    balance = row_int(bay, "current_kg") + delta_kg
    if balance < 0:
        raise ConflictError(
            f"bay {bay['code']} holds {bay['current_kg']} kg, cannot move {-delta_kg} kg out"
        )
    if balance > row_int(bay, "capacity_kg"):
        raise ConflictError(
            f"bay {bay['code']} capacity {bay['capacity_kg']} kg cannot take {delta_kg} kg more"
        )
    return balance


def _apply_bay_delta(
    store: Store, registry: SpecRegistry, bay: dict[str, object], delta_kg: int, actor: str
) -> dict[str, object]:
    balance = _bay_balance_after(bay, delta_kg)
    updated = update_record(
        store, registry, "storage-bay", row_int(bay, "id"), {"current_kg": balance}, actor=actor
    )
    status = str(updated["status"])
    if balance == row_int(updated, "capacity_kg") and status == "active":
        updated = transition_record(
            store, registry, "storage-bay", row_int(bay, "id"), "full", actor=actor
        )
    elif balance < row_int(updated, "capacity_kg") and status == "full":
        updated = transition_record(
            store, registry, "storage-bay", row_int(bay, "id"), "active", actor=actor
        )
    return updated


def move_stock(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    material_id: int,
    moved_on: str,
    quantity_kg: int,
    moved_by: str,
    from_bay_id: int | None = None,
    to_bay_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Move stock between bays, or in/out of the yard, atomically.

    A missing from-bay means material arriving; a missing to-bay
    means dispatch out. Both balances and the movement record
    land together, and a bay that fills or frees follows its
    status. Closed and maintenance bays refuse movements.
    """
    require_date("moved_on", moved_on)
    _require_positive("quantity_kg", quantity_kg)
    if from_bay_id is None and to_bay_id is None:
        raise ValidationError("a movement needs a from-bay, a to-bay, or both")
    if from_bay_id is not None and from_bay_id == to_bay_id:
        raise ValidationError("from-bay and to-bay must differ")
    with store.transaction():
        from_bay = None
        to_bay = None
        if from_bay_id is not None:
            from_bay = get_record(store, registry, "storage-bay", from_bay_id)
            if str(from_bay["status"]) not in ("active", "full"):
                raise ConflictError(f"bay {from_bay['code']} is {from_bay['status']}")
            _bay_balance_after(from_bay, -quantity_kg)
        if to_bay_id is not None:
            to_bay = get_record(store, registry, "storage-bay", to_bay_id)
            if str(to_bay["status"]) not in ("active", "full"):
                raise ConflictError(f"bay {to_bay['code']} is {to_bay['status']}")
            _bay_balance_after(to_bay, quantity_kg)
        values: dict[str, object] = {
            "code": code,
            "material_id": material_id,
            "moved_on": moved_on,
            "quantity_kg": quantity_kg,
            "moved_by": moved_by,
        }
        if from_bay_id is not None:
            values["from_bay_id"] = from_bay_id
        if to_bay_id is not None:
            values["to_bay_id"] = to_bay_id
        movement = create_record(store, registry, "bay-movement", values, actor=actor)
        if from_bay is not None:
            _apply_bay_delta(store, registry, from_bay, -quantity_kg, actor)
        if to_bay is not None:
            _apply_bay_delta(store, registry, to_bay, quantity_kg, actor)
    return movement


def survey_stockpile(
    store: Store,
    registry: SpecRegistry,
    stockpile_id: int,
    *,
    code: str,
    surveyed_on: str,
    surveyor: str,
    volume_m3_x10: int,
    density_kg_per_m3: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Survey a stockpile, storing variance against the last estimate."""
    require_date("surveyed_on", surveyed_on)
    estimated = pile_kg(volume_m3_x10, density_kg_per_m3)
    with store.transaction():
        pile = get_record(store, registry, "stockpile", stockpile_id)
        if str(pile["status"]) == "closed":
            raise ConflictError(f"stockpile {pile['code']} is closed")
        variance = estimated - row_int(pile, "estimated_kg")
        survey = create_record(
            store,
            registry,
            "stockpile-survey",
            {
                "code": code,
                "stockpile_id": stockpile_id,
                "surveyed_on": surveyed_on,
                "surveyor": surveyor,
                "volume_m3_x10": volume_m3_x10,
                "density_kg_per_m3": density_kg_per_m3,
                "estimated_kg": estimated,
                "variance_kg": variance,
            },
            actor=actor,
        )
        updated = update_record(
            store,
            registry,
            "stockpile",
            stockpile_id,
            {
                "volume_m3_x10": volume_m3_x10,
                "density_kg_per_m3": density_kg_per_m3,
                "estimated_kg": estimated,
            },
            actor=actor,
        )
    return {"survey": survey, "stockpile": updated, "variance_kg": variance}


def reconcile_count(
    store: Store, registry: SpecRegistry, count_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reconcile a counting inventory count against its lines.

    Each line's variance is recomputed from book and counted
    kilograms, the bay balance is restated to the counted figure,
    and the count totals land with the reconciled status in one
    transaction. A bay counted above capacity refuses the whole
    reconciliation rather than clamping the truth.
    """
    with store.transaction():
        count = get_record(store, registry, "inventory-count", count_id)
        if str(count["status"]) != "counting":
            raise ConflictError(f"count {count['code']} is {count['status']}, not counting")
        lines = list_all_records(store, registry, "count-line", filters={"count_id": count_id})
        if not lines:
            raise ConflictError(f"count {count['code']} has no lines to reconcile")
        book_total = 0
        counted_total = 0
        variance_cents_total = 0
        for line in lines:
            variance = count_variance(
                book_kg=row_int(line, "book_kg"),
                counted_kg=row_int(line, "counted_kg"),
                unit_value_cents_per_tonne=row_int(line, "unit_value_cents_per_tonne"),
            )
            bay = get_record(store, registry, "storage-bay", row_int(line, "bay_id"))
            if variance.counted_kg > row_int(bay, "capacity_kg"):
                raise ConflictError(
                    f"counted {variance.counted_kg} kg exceeds bay {bay['code']} "
                    f"capacity {bay['capacity_kg']} kg"
                )
            update_record(
                store,
                registry,
                "count-line",
                row_int(line, "id"),
                {"variance_kg": variance.variance_kg, "variance_cents": variance.variance_cents},
                actor=actor,
            )
            _apply_bay_delta(
                store, registry, bay, variance.counted_kg - row_int(bay, "current_kg"), actor
            )
            book_total += variance.book_kg
            counted_total += variance.counted_kg
            variance_cents_total += variance.variance_cents
        update_record(
            store,
            registry,
            "inventory-count",
            count_id,
            {
                "book_kg": book_total,
                "counted_kg": counted_total,
                "variance_kg": counted_total - book_total,
                "variance_cents": variance_cents_total,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "inventory-count", count_id, "reconciled", actor=actor
        )


def release_quarantine_hold(
    store: Store,
    registry: SpecRegistry,
    hold_id: int,
    *,
    released_on: str,
    dispose: bool = False,
    actor: str = "cli",
) -> dict[str, object]:
    """Release a quarantine hold, or dispose of the held material.

    Disposal draws the held kilograms out of its bay when one is
    named; release leaves the balance untouched.
    """
    require_date("released_on", released_on)
    with store.transaction():
        hold = get_record(store, registry, "quarantine-hold", hold_id)
        if str(hold["status"]) != "held":
            raise ConflictError(f"quarantine hold {hold['code']} is {hold['status']}, not held")
        if released_on < str(hold["held_on"]):
            raise ValidationError("released_on must not be before held_on")
        if dispose and hold["bay_id"] is not None:
            bay = get_record(store, registry, "storage-bay", row_int(hold, "bay_id"))
            _apply_bay_delta(store, registry, bay, -row_int(hold, "quantity_kg"), actor)
        update_record(
            store, registry, "quarantine-hold", hold_id, {"released_on": released_on}, actor=actor
        )
        target = "disposed" if dispose else "released"
        return transition_record(store, registry, "quarantine-hold", hold_id, target, actor=actor)


def book_loading_slot(
    store: Store, registry: SpecRegistry, slot_id: int, *, quantity_kg: int, actor: str = "cli"
) -> dict[str, object]:
    """Book kilograms against an open loading slot.

    Bookings accumulate up to slot capacity and the slot moves to
    booked on the first booking; overlapping booked slots on the
    same bay and day refuse a new booking at booking time.
    """
    _require_positive("quantity_kg", quantity_kg)
    with store.transaction():
        slot = get_record(store, registry, "loading-slot", slot_id)
        if str(slot["status"]) not in ("open", "booked"):
            raise ConflictError(f"loading slot {slot['code']} is {slot['status']}, not bookable")
        booked = row_int(slot, "booked_kg") + quantity_kg
        if booked > row_int(slot, "capacity_kg"):
            raise ConflictError(
                f"slot {slot['code']} capacity {slot['capacity_kg']} kg cannot take "
                f"{quantity_kg} kg more"
            )
        same_day = list_all_records(
            store, registry, "loading-slot", filters={"bay_id": row_int(slot, "bay_id")}
        )
        for other in same_day:
            if row_int(other, "id") == slot_id or str(other["status"]) not in ("booked", "loading"):
                continue
            if str(other["slot_on"]) != str(slot["slot_on"]):
                continue
            if slots_overlap(
                row_int(slot, "start_minute"),
                row_int(slot, "duration_minutes"),
                row_int(other, "start_minute"),
                row_int(other, "duration_minutes"),
            ):
                raise ConflictError(f"slot {slot['code']} overlaps booked slot {other['code']}")
        updated = update_record(
            store, registry, "loading-slot", slot_id, {"booked_kg": booked}, actor=actor
        )
        if str(updated["status"]) == "open":
            updated = transition_record(
                store, registry, "loading-slot", slot_id, "booked", actor=actor
            )
    return updated
