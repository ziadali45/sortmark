"""Downtime logic: availability, reliability and recorded events.

Pure rules first: availability and downtime share in basis
points, mean time to repair and between failures, and the minute
of day an event ends. Database operations below wrap the record
engine in single transactions, so recording an event also
accumulates its duration onto a linked work order as one unit.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative


def availability_bp(planned_minutes: int, downtime_minutes: int) -> int:
    """Uptime share of planned minutes in basis points, floored.

    Exact integer arithmetic: 960 planned and 96 down is 9000 bp.
    Downtime beyond the plan is a caller error here; reports clamp
    before calling so a bad event cannot hide in an aggregate.
    """
    require_non_negative("planned_minutes", planned_minutes)
    require_non_negative("downtime_minutes", downtime_minutes)
    if downtime_minutes > planned_minutes:
        raise ValidationError("downtime_minutes cannot exceed planned_minutes")
    if planned_minutes == 0:
        return 0
    return ratio_bp(planned_minutes - downtime_minutes, planned_minutes)


def downtime_share_bp(planned_minutes: int, downtime_minutes: int) -> int:
    """Downtime share of planned minutes; complements availability."""
    require_non_negative("planned_minutes", planned_minutes)
    require_non_negative("downtime_minutes", downtime_minutes)
    if downtime_minutes > planned_minutes:
        raise ValidationError("downtime_minutes cannot exceed planned_minutes")
    return ratio_bp(downtime_minutes, planned_minutes)


def mttr_minutes(total_downtime_minutes: int, failures: int) -> int:
    """Mean time to repair, half-up; zero failures reports zero."""
    require_non_negative("total_downtime_minutes", total_downtime_minutes)
    require_non_negative("failures", failures)
    if failures == 0:
        return 0
    return div_half_up(total_downtime_minutes, failures)


def mtbf_minutes(operating_minutes: int, failures: int) -> int:
    """Mean operating minutes between failures, half-up."""
    require_non_negative("operating_minutes", operating_minutes)
    require_non_negative("failures", failures)
    if failures == 0:
        return 0
    return div_half_up(operating_minutes, failures)


def downtime_end_minute(start_minute: int, duration_minutes: int) -> int:
    """Minute of day downtime ends, wrapping past midnight."""
    if isinstance(start_minute, bool) or not isinstance(start_minute, int):
        raise ValidationError("start_minute must be an integer")
    if not 0 <= start_minute <= 1439:
        raise ValidationError("start_minute must be between 0 and 1439")
    require_non_negative("duration_minutes", duration_minutes)
    return (start_minute + duration_minutes) % 1440
