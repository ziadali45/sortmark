"""Planning operations on live plans, and planning reports.

Reserving capacity, recording actuals against a plan line,
raising a variance review, scoring a forecast, approving a
planned downtime window and completing or sweeping plans are
the operations that keep a frozen plan honest; each runs in one
transaction through the declared status transitions, with exact
figures from :mod:`sortmark.planning`. The reports aggregate in
SQL and only divide in Python, so a reported utilisation, MAPE
or coverage figure reproduces from stored totals.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.planning import LIVE_RESERVATION_STATUSES, dates_overlap
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


def reservation_conflicts(
    store: Store,
    registry: SpecRegistry,
    *,
    line_id: int,
    starts_on: str,
    ends_on: str,
    reserved_minutes: int,
    capacity_id: int | None = None,
) -> tuple[str, ...]:
    """Why a new reservation would clash on one sorting line.

    Live reservations overlapping the dates share the line, so
    their minutes plus the new minutes must fit the capacity
    period's productive minutes when a capacity row is named;
    an approved downtime window overlapping the dates is a hard
    clash regardless of minutes.
    """
    require_date("starts_on", starts_on)
    require_date("ends_on", ends_on)
    if ends_on < starts_on:
        raise ValidationError("ends_on must not be before starts_on")
    if isinstance(reserved_minutes, bool) or not isinstance(reserved_minutes, int):
        raise ValidationError("reserved_minutes must be an integer")
    if reserved_minutes <= 0:
        raise ValidationError("reserved_minutes must be positive")
    conflicts: list[str] = []
    existing = list_records(
        store, registry, "capacity-reservation", filters={"line_id": line_id}, limit=1000
    )
    live = [
        row
        for row in existing
        if str(row["status"]) in LIVE_RESERVATION_STATUSES
        and dates_overlap(str(row["starts_on"]), str(row["ends_on"]), starts_on, ends_on)
    ]
    if capacity_id is not None:
        capacity = get_record(store, registry, "line-capacity", capacity_id)
        productive = row_int(capacity, "available_minutes") - row_int(
            capacity, "downtime_minutes"
        )
        booked = sum(row_int(row, "reserved_minutes") for row in live)
        if booked + reserved_minutes > productive:
            conflicts.append(
                f"line reservations {booked + reserved_minutes} minutes "
                f"exceed productive capacity {productive} minutes"
            )
    windows = list_records(
        store, registry, "downtime-window-plan", filters={"line_id": line_id}, limit=1000
    )
    for window in windows:
        if str(window["status"]) == "approved" and dates_overlap(
            str(window["starts_on"]), str(window["ends_on"]), starts_on, ends_on
        ):
            conflicts.append(
                f"approved downtime window {window['code']} overlaps the reservation"
            )
    return tuple(conflicts)
