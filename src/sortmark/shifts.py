"""Shift rostering: scheduling and lifecycle transitions.

Exact minute arithmetic, pay and overlap rules live in
:mod:`sortmark.shift_rules`, staffing reports in
:mod:`sortmark.shift_reports`; this module applies the rules to
stored shifts.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.records import create_record, get_record
from sortmark.shift_rules import intervals_overlap, net_minutes, shift_interval
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import add_days, require_int

ACTIVE_SHIFT_STATUSES = ("scheduled", "confirmed", "completed")


def find_overlaps(
    store: Store,
    user_id: int,
    shift_date: str,
    start_minute: int,
    end_minute: int,
    *,
    exclude_shift_id: int | None = None,
) -> list[dict[str, object]]:
    """Existing active shifts for the user clashing with the proposal.

    Only the user's shifts on the neighbouring dates are loaded, so
    overnight spill in both directions is covered without a scan.
    """
    proposed = shift_interval(shift_date, start_minute, end_minute)
    rows = store.query(
        "SELECT * FROM shifts WHERE user_id = ? AND shift_date BETWEEN ? AND ? "
        "AND status IN ('scheduled', 'confirmed', 'completed') ORDER BY id",
        (
            user_id,
            add_days("shift_date", shift_date, -1),
            add_days("shift_date", shift_date, 1),
        ),
    )
    clashes: list[dict[str, object]] = []
    for row in rows:
        if exclude_shift_id is not None and int(str(row["id"])) == exclude_shift_id:
            continue
        existing = shift_interval(
            str(row["shift_date"]), int(str(row["start_minute"])), int(str(row["end_minute"]))
        )
        if intervals_overlap(proposed, existing):
            clashes.append(row)
    return clashes


def schedule_shift(
    store: Store, registry: SpecRegistry, values: dict[str, object], *, actor: str = "cli"
) -> dict[str, object]:
    """Roster a shift after user, facility, line and overlap checks."""
    user_id = require_int("user_id", values.get("user_id"), minimum=1)
    facility_id = require_int("facility_id", values.get("facility_id"), minimum=1)
    user = get_record(store, registry, "user", user_id)
    if user["status"] != "active":
        raise ConflictError(f"user {user['code']} is not active")
    if int(str(user["facility_id"])) != facility_id:
        raise ConflictError(f"user {user['code']} belongs to another facility")
    line_id = values.get("line_id")
    if line_id is not None:
        line = get_record(store, registry, "line", require_int("line_id", line_id, minimum=1))
        if int(str(line["facility_id"])) != facility_id:
            raise ConflictError(f"line {line['code']} belongs to another facility")
    start = require_int("start_minute", values.get("start_minute"), minimum=0, maximum=1439)
    end = require_int("end_minute", values.get("end_minute"), minimum=0, maximum=1439)
    net_minutes(start, end, require_int("break_minutes", values.get("break_minutes", 0), minimum=0))
    clashes = find_overlaps(store, user_id, str(values.get("shift_date", "")), start, end)
    if clashes:
        codes = ", ".join(str(row["code"]) for row in clashes)
        raise ConflictError(f"shift overlaps existing shift(s): {codes}")
    prepared = {key: value for key, value in values.items() if value is not None}
    return create_record(store, registry, "shift", prepared, actor=actor)


def confirm_shift(
    store: Store, registry: SpecRegistry, shift_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "shift", shift_id, "confirmed", actor=actor)


def complete_shift(
    store: Store, registry: SpecRegistry, shift_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "shift", shift_id, "completed", actor=actor)


def cancel_shift(
    store: Store, registry: SpecRegistry, shift_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "shift", shift_id, "cancelled", actor=actor)


def mark_no_show(
    store: Store, registry: SpecRegistry, shift_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "shift", shift_id, "no_show", actor=actor)
