"""Safety operations: permits, risk scoring, incident actions, LOTO.

Risk is the five-by-five matrix product, banded low/medium/high/
extreme at fixed cut points so a score always reproduces from its
two axes. Incident severity scoring weights the recorded severity
with injuries and lost days, capped so one bad event cannot swamp
the scale. Permits are issued and closed atomically with their
status transition, refuse overlapping active permits for the same
equipment and type, and expire by sweep once their window passes.
Lockout-tagout refuses a second applied lock on one machine and
moves the equipment to maintenance and back in the same transaction
as the lock itself. Inspection, drill, PPE and training operations
and the aggregate reports live in :mod:`sortmark.safety_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import require_non_negative
from sortmark.validation import require_date

SEVERITY_BASE = {"minor": 10, "major": 40, "critical": 100}
SEVERITY_CAP = 200


def _matrix_axis(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
        raise ValidationError(f"{name} must be an integer between 1 and 5")
    return value


def risk_score(likelihood: int, consequence: int) -> int:
    """Five-by-five matrix product, 1..25."""
    return _matrix_axis("likelihood", likelihood) * _matrix_axis("consequence", consequence)


def risk_band(score: int) -> str:
    """Band for a matrix score: 1-4 low, 5-9 medium, 10-16 high."""
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 25:
        raise ValidationError("score must be an integer between 1 and 25")
    if score <= 4:
        return "low"
    if score <= 9:
        return "medium"
    if score <= 16:
        return "high"
    return "extreme"


def incident_severity_score(
    severity: str, *, injuries: int = 0, lost_days: int = 0, near_miss: bool = False
) -> int:
    """Exact severity score for one incident, capped at 200.

    Base by recorded severity (minor 10, major 40, critical 100),
    plus 15 per injury and 2 per lost day. A near miss with no
    injury scores half its base, floored: it still counts, but an
    event that hurt nobody never outranks one that did at the same
    recorded severity.
    """
    if severity not in SEVERITY_BASE:
        raise ValidationError(f"severity must be one of {', '.join(SEVERITY_BASE)}")
    require_non_negative("injuries", injuries)
    require_non_negative("lost_days", lost_days)
    score = SEVERITY_BASE[severity] + 15 * injuries + 2 * lost_days
    if near_miss and injuries == 0:
        score = SEVERITY_BASE[severity] // 2 + 2 * lost_days
    return min(score, SEVERITY_CAP)


def severity_band(score: int) -> str:
    """Reporting band for a severity score."""
    require_non_negative("score", score)
    if score < 25:
        return "minor"
    if score < 75:
        return "major"
    if score < 150:
        return "critical"
    return "catastrophic"


def permit_blockers(permit: dict[str, object], on_date: str) -> tuple[str, ...]:
    """Reasons a permit does not authorise work on ``on_date``."""
    require_date("on_date", on_date)
    blockers: list[str] = []
    if permit["status"] != "active":
        blockers.append(f"permit {permit['code']} is {permit['status']}, not active")
    if str(permit["valid_from"]) > on_date:
        blockers.append(f"permit {permit['code']} is not valid until {permit['valid_from']}")
    if str(permit["valid_to"]) < on_date:
        blockers.append(f"permit {permit['code']} expired {permit['valid_to']}")
    return tuple(blockers)
