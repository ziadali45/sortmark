"""Site services: schedule generation, visit scoring, credits, stock.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`: scores are basis points rounded half-up once,
patrol coverage is floored so it never overstates, and a missed
visit's credit is a basis-point share of the visit fee in cents,
capped at the fee itself. Multi-step operations (generating due
visits, completing or missing a visit, loaning and returning keys,
issuing and returning uniforms) run in one transaction and move
records only through their declared status transitions, so a refused
step leaves no half-updated stock or copies-out count behind.
Reports and the overdue sweep live in
:mod:`sortmark.services_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import BP_WHOLE, bp_share_cents, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import parse_date, require_date, require_percent_bp


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def due_dates(
    *,
    starts_on: str,
    frequency_days: int,
    through_on: str,
    ends_on: str = "",
) -> tuple[str, ...]:
    """Occurrence dates from ``starts_on`` stepping ``frequency_days``.

    The first occurrence is ``starts_on`` itself; later ones add whole
    frequency steps. Dates after ``through_on`` are excluded, and a
    non-empty ``ends_on`` caps the series inclusively. A ``through_on``
    before the start yields no dates rather than an error, so a
    generation run ahead of a schedule's start is a clean no-op.
    """
    start = parse_date("starts_on", starts_on)
    through = parse_date("through_on", through_on)
    _require_positive("frequency_days", frequency_days)
    end = parse_date("ends_on", ends_on) if ends_on else None
    if end is not None and end < start:
        raise ValidationError("ends_on must not be before starts_on")
    dates: list[str] = []
    current = start
    while current <= through and (end is None or current <= end):
        dates.append(current.isoformat())
        current += timedelta(days=frequency_days)
    return tuple(dates)


def next_due_after(
    *, starts_on: str, frequency_days: int, after_on: str, ends_on: str = ""
) -> str:
    """First occurrence strictly after ``after_on``, or "" past the end.

    Occurrences anchor on ``starts_on``: the answer is the smallest
    ``starts_on + k * frequency_days`` greater than ``after_on``,
    computed arithmetically rather than by stepping, and empty when
    that date falls beyond a non-empty ``ends_on``.
    """
    start = parse_date("starts_on", starts_on)
    after = parse_date("after_on", after_on)
    _require_positive("frequency_days", frequency_days)
    if after < start:
        candidate = start
    else:
        steps = (after - start).days // frequency_days + 1
        candidate = start + timedelta(days=steps * frequency_days)
    if ends_on and candidate > parse_date("ends_on", ends_on):
        return ""
    return candidate.isoformat()


def visit_score_bp(
    *,
    tasks_done: int,
    tasks_total: int,
    days_late: int = 0,
    grace_days: int = 0,
    late_penalty_bp_per_day: int = 0,
) -> int:
    """Completion score: tasks share half-up, minus late penalty.

    The task share is ``tasks_done / tasks_total`` in basis points,
    rounded half-up once and capped at 10000. Each day late beyond
    the grace period deducts ``late_penalty_bp_per_day``; the result
    never drops below zero.
    """
    _require_non_negative("tasks_done", tasks_done)
    _require_positive("tasks_total", tasks_total)
    _require_non_negative("days_late", days_late)
    _require_non_negative("grace_days", grace_days)
    require_percent_bp("late_penalty_bp_per_day", late_penalty_bp_per_day)
    if tasks_done > tasks_total:
        raise ValidationError("tasks_done cannot exceed tasks_total")
    share = min(BP_WHOLE, div_half_up(tasks_done * BP_WHOLE, tasks_total))
    penalty = max(0, days_late - grace_days) * late_penalty_bp_per_day
    return max(0, share - penalty)
