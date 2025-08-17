"""Service scoring: visit scores, missed credits, inspections."""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, bp_share_cents, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.money import require_positive as _require_positive
from sortmark.validation import parse_date, require_percent_bp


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


@dataclass(frozen=True)
class MissedCredit:
    """Itemised service credit for one missed visit, in cents."""

    days_overdue: int
    chargeable_days: int
    rate_bp: int
    amount_cents: int


def missed_visit_credit(
    *,
    visit_fee_cents: int,
    credit_rate_bp: int,
    credit_per_day_bp: int,
    days_overdue: int,
    grace_days: int = 0,
) -> MissedCredit:
    """Exact credit for a visit missed past its grace period.

    The rate is the flat ``credit_rate_bp`` plus
    ``credit_per_day_bp`` for each chargeable day (overdue days
    beyond grace), capped at 10000 bp so the credit never exceeds
    the visit fee. Inside grace there is no credit at all.
    """
    _require_non_negative("visit_fee_cents", visit_fee_cents)
    _require_non_negative("days_overdue", days_overdue)
    _require_non_negative("grace_days", grace_days)
    require_percent_bp("credit_rate_bp", credit_rate_bp)
    require_percent_bp("credit_per_day_bp", credit_per_day_bp)
    chargeable = max(0, days_overdue - grace_days)
    if chargeable == 0:
        return MissedCredit(days_overdue, 0, 0, 0)
    rate = min(BP_WHOLE, credit_rate_bp + chargeable * credit_per_day_bp)
    return MissedCredit(
        days_overdue=days_overdue,
        chargeable_days=chargeable,
        rate_bp=rate,
        amount_cents=bp_share_cents(visit_fee_cents, rate),
    )


def patrol_coverage_bp(checkpoints_hit: int, checkpoints_total: int) -> int:
    """Checkpoint coverage in bp, floored so it never overstates."""
    _require_non_negative("checkpoints_hit", checkpoints_hit)
    _require_positive("checkpoints_total", checkpoints_total)
    if checkpoints_hit > checkpoints_total:
        raise ValidationError("checkpoints_hit cannot exceed checkpoints_total")
    return ratio_bp(checkpoints_hit, checkpoints_total)


def inspection_score_bp(checks_passed: int, checks_total: int) -> int:
    """Checks passed as basis points, rounded half-up once."""
    _require_non_negative("checks_passed", checks_passed)
    _require_positive("checks_total", checks_total)
    if checks_passed > checks_total:
        raise ValidationError("checks_passed cannot exceed checks_total")
    return div_half_up(checks_passed * BP_WHOLE, checks_total)


def inspection_grade(score_bp: int) -> str:
    """Letter grade for an inspection score: A from 9000 bp down."""
    require_percent_bp("score_bp", score_bp)
    if score_bp >= 9000:
        return "A"
    if score_bp >= 7500:
        return "B"
    if score_bp >= 6000:
        return "C"
    if score_bp >= 4000:
        return "D"
    return "E"


def days_overdue(due_on: str, on_date: str) -> int:
    """Whole days ``on_date`` is past ``due_on``; zero when not late."""
    due = parse_date("due_on", due_on)
    on = parse_date("on_date", on_date)
    return max(0, (on - due).days)
