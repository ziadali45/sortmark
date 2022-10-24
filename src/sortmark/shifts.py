"""Shift rostering: exact minute arithmetic, overlap and staffing.

Times are integer minutes since midnight. An end at or before the
start means the shift runs overnight into the next day, so a night
shift 22:00-06:00 is 480 gross minutes. Pay is integer cents with
half-up rounding applied once to the whole shift.
"""

from __future__ import annotations

from datetime import date, timedelta

from sortmark.errors import ValidationError
from sortmark.store import Store
from sortmark.validation import require_date, require_int

STANDARD_SHIFT_MINUTES = 480
DEFAULT_OVERTIME_BP = 15_000  # 150.00% of the hourly rate
ACTIVE_SHIFT_STATUSES = ("scheduled", "confirmed", "completed")
MINUTES_PER_DAY = 1440

# SQL expression for net minutes of a shifts row aliased ``s``.
NET_MINUTES_SQL = (
    "(CASE WHEN s.end_minute > s.start_minute "
    "THEN s.end_minute - s.start_minute "
    "ELSE s.end_minute + 1440 - s.start_minute END) - s.break_minutes"
)


def gross_minutes(start_minute: int, end_minute: int) -> int:
    """Shift length before breaks; end <= start runs overnight."""
    require_int("start_minute", start_minute, minimum=0, maximum=1439)
    require_int("end_minute", end_minute, minimum=0, maximum=1439)
    if end_minute == start_minute:
        raise ValidationError("shift end_minute cannot equal start_minute")
    if end_minute > start_minute:
        return end_minute - start_minute
    return end_minute + MINUTES_PER_DAY - start_minute


def net_minutes(start_minute: int, end_minute: int, break_minutes: int = 0) -> int:
    """Paid minutes: gross length minus unpaid break."""
    require_int("break_minutes", break_minutes, minimum=0)
    gross = gross_minutes(start_minute, end_minute)
    if break_minutes >= gross:
        raise ValidationError("break_minutes must be shorter than the shift")
    return gross - break_minutes


def shift_net_minutes(shift: dict[str, object]) -> int:
    return net_minutes(
        int(str(shift["start_minute"])),
        int(str(shift["end_minute"])),
        int(str(shift["break_minutes"])),
    )


def overtime_minutes(net: int, standard: int = STANDARD_SHIFT_MINUTES) -> int:
    require_int("net_minutes", net, minimum=0)
    require_int("standard_minutes", standard, minimum=1)
    return max(0, net - standard)


def regular_minutes(net: int, standard: int = STANDARD_SHIFT_MINUTES) -> int:
    require_int("net_minutes", net, minimum=0)
    require_int("standard_minutes", standard, minimum=1)
    return min(net, standard)


def shift_pay_cents(
    net: int,
    hourly_rate_cents: int,
    *,
    standard: int = STANDARD_SHIFT_MINUTES,
    overtime_bp: int = DEFAULT_OVERTIME_BP,
) -> int:
    """Exact pay: regular minutes at rate, overtime at rate*bp/10000.

    One half-up rounding at the end keeps the result reproducible:
    pay = (regular*rate*10000 + overtime*rate*bp) / (60*10000).
    """
    require_int("hourly_rate_cents", hourly_rate_cents, minimum=0)
    require_int("overtime_bp", overtime_bp, minimum=0)
    regular = regular_minutes(net, standard)
    overtime = overtime_minutes(net, standard)
    numerator = regular * hourly_rate_cents * 10_000 + overtime * hourly_rate_cents * overtime_bp
    denominator = 60 * 10_000
    return (numerator + denominator // 2) // denominator


def shift_interval(shift_date: str, start_minute: int, end_minute: int) -> tuple[int, int]:
    """Absolute minute interval; overnight ends land on the next day."""
    day = date.fromisoformat(require_date("shift_date", shift_date))
    start = day.toordinal() * MINUTES_PER_DAY + start_minute
    return start, start + gross_minutes(start_minute, end_minute)


def intervals_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Touching endpoints do not overlap: back-to-back is allowed."""
    return a[0] < b[1] and b[0] < a[1]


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
    day = date.fromisoformat(require_date("shift_date", shift_date))
    proposed = shift_interval(shift_date, start_minute, end_minute)
    rows = store.query(
        "SELECT * FROM shifts WHERE user_id = ? AND shift_date BETWEEN ? AND ? "
        "AND status IN ('scheduled', 'confirmed', 'completed') ORDER BY id",
        (user_id, (day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat()),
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
