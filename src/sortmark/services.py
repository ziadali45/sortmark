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


def _schedule_visits(
    store: Store, registry: SpecRegistry, schedule_id: int
) -> list[dict[str, object]]:
    return list_records(
        store, registry, "service-visit", filters={"schedule_id": schedule_id}, limit=1000
    )


def generate_due_visits(
    store: Store,
    registry: SpecRegistry,
    schedule_id: int,
    *,
    through_on: str,
    code_prefix: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Create scheduled visits for every occurrence due by a date.

    Occurrences anchor on the schedule start and step by its
    frequency, capped inclusively by its end date. A due date that
    already has a visit in any status is skipped, so re-running a
    generation is idempotent. Visit codes are the prefix plus the
    due date (``CLN-20270105``); a code clash rolls the whole run
    back. ``next_due_on`` advances past ``through_on`` in the same
    transaction, and a schedule whose series has ended moves to
    ``ended``. Only an active schedule generates visits.
    """
    require_date("through_on", through_on)
    schedule = get_record(store, registry, "service-schedule", schedule_id)
    if str(schedule["status"]) != "active":
        raise ConflictError(
            f"service schedule {schedule['code']} is {schedule['status']}, not active"
        )
    occurrences = due_dates(
        starts_on=str(schedule["starts_on"]),
        frequency_days=row_int(schedule, "frequency_days"),
        through_on=through_on,
        ends_on=str(schedule["ends_on"]),
    )
    existing = {str(visit["due_on"]) for visit in _schedule_visits(store, registry, schedule_id)}
    created: list[dict[str, object]] = []
    with store.transaction():
        for due_on in occurrences:
            if due_on in existing:
                continue
            created.append(
                create_record(
                    store,
                    registry,
                    "service-visit",
                    {
                        "code": f"{code_prefix}-{due_on.replace('-', '')}",
                        "schedule_id": schedule_id,
                        "due_on": due_on,
                        "tasks_total": row_int(schedule, "tasks_per_visit"),
                    },
                    actor=actor,
                )
            )
        following = next_due_after(
            starts_on=str(schedule["starts_on"]),
            frequency_days=row_int(schedule, "frequency_days"),
            after_on=through_on,
            ends_on=str(schedule["ends_on"]),
        )
        if following:
            updated = update_record(
                store,
                registry,
                "service-schedule",
                schedule_id,
                {"next_due_on": following},
                actor=actor,
            )
        elif str(schedule["ends_on"]) and through_on >= str(schedule["ends_on"]):
            updated = transition_record(
                store, registry, "service-schedule", schedule_id, "ended", actor=actor
            )
        else:
            updated = schedule
    return {"schedule": updated, "visits": created, "created": len(created)}


def complete_visit(
    store: Store,
    registry: SpecRegistry,
    visit_id: int,
    *,
    visited_on: str,
    tasks_done: int,
    collected_kg: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a scheduled visit and store its exact score.

    The score is the tasks share in basis points less the schedule's
    late penalty for days beyond grace. ``collected_kg`` records what
    an internal waste round lifted. A visit cannot be completed
    before its schedule starts, and tasks done cannot exceed the
    visit's task total.
    """
    require_date("visited_on", visited_on)
    _require_non_negative("collected_kg", collected_kg)
    visit = get_record(store, registry, "service-visit", visit_id)
    if str(visit["status"]) != "scheduled":
        raise ConflictError(f"service visit {visit['code']} is {visit['status']}, not scheduled")
    schedule = get_record(store, registry, "service-schedule", row_int(visit, "schedule_id"))
    if visited_on < str(schedule["starts_on"]):
        raise ConflictError(
            f"visit {visit['code']} cannot complete before schedule "
            f"{schedule['code']} starts {schedule['starts_on']}"
        )
    score = visit_score_bp(
        tasks_done=tasks_done,
        tasks_total=row_int(visit, "tasks_total"),
        days_late=days_overdue(str(visit["due_on"]), visited_on),
        grace_days=row_int(schedule, "grace_days"),
        late_penalty_bp_per_day=row_int(schedule, "late_penalty_bp_per_day"),
    )
    with store.transaction():
        update_record(
            store,
            registry,
            "service-visit",
            visit_id,
            {
                "visited_on": visited_on,
                "tasks_done": tasks_done,
                "collected_kg": collected_kg,
                "score_bp": score,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "service-visit", visit_id, "completed", actor=actor
        )


def mark_visit_missed(
    store: Store,
    registry: SpecRegistry,
    visit_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a scheduled visit missed and store its service credit.

    The visit must be past due plus the schedule's grace period; the
    credit is the flat rate plus the per-day rate for each chargeable
    day, capped at the visit fee, in exact cents.
    """
    require_date("on_date", on_date)
    visit = get_record(store, registry, "service-visit", visit_id)
    if str(visit["status"]) != "scheduled":
        raise ConflictError(f"service visit {visit['code']} is {visit['status']}, not scheduled")
    schedule = get_record(store, registry, "service-schedule", row_int(visit, "schedule_id"))
    overdue = days_overdue(str(visit["due_on"]), on_date)
    credit = missed_visit_credit(
        visit_fee_cents=row_int(schedule, "visit_fee_cents"),
        credit_rate_bp=row_int(schedule, "credit_rate_bp"),
        credit_per_day_bp=row_int(schedule, "credit_per_day_bp"),
        days_overdue=overdue,
        grace_days=row_int(schedule, "grace_days"),
    )
    if credit.chargeable_days == 0:
        raise ConflictError(
            f"visit {visit['code']} is not past due plus grace on {on_date}"
        )
    with store.transaction():
        update_record(
            store,
            registry,
            "service-visit",
            visit_id,
            {"credit_cents": credit.amount_cents},
            actor=actor,
        )
        return transition_record(store, registry, "service-visit", visit_id, "missed", actor=actor)


def complete_patrol(
    store: Store,
    registry: SpecRegistry,
    patrol_id: int,
    *,
    checkpoints_hit: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a planned or in-progress patrol with exact coverage.

    Coverage is checkpoints hit over checkpoints total, floored in
    basis points. Hits cannot exceed the route total, and a route
    with no checkpoints cannot be scored.
    """
    patrol = get_record(store, registry, "security-patrol", patrol_id)
    if str(patrol["status"]) not in ("planned", "in_progress"):
        raise ConflictError(
            f"security patrol {patrol['code']} is {patrol['status']}, not completable"
        )
    coverage = patrol_coverage_bp(checkpoints_hit, row_int(patrol, "checkpoints_total"))
    with store.transaction():
        update_record(
            store,
            registry,
            "security-patrol",
            patrol_id,
            {"checkpoints_hit": checkpoints_hit, "coverage_bp": coverage},
            actor=actor,
        )
        return transition_record(
            store, registry, "security-patrol", patrol_id, "completed", actor=actor
        )


def complete_inspection(
    store: Store,
    registry: SpecRegistry,
    inspection_id: int,
    *,
    checks_passed: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a planned facility inspection and store its score.

    The score is checks passed over checks total in basis points,
    half-up; the letter grade derives from the stored score through
    :func:`inspection_grade` rather than being stored twice.
    """
    inspection = get_record(store, registry, "facility-inspection", inspection_id)
    if str(inspection["status"]) != "planned":
        raise ConflictError(
            f"facility inspection {inspection['code']} is {inspection['status']}, not planned"
        )
    score = inspection_score_bp(checks_passed, row_int(inspection, "checks_total"))
    with store.transaction():
        update_record(
            store,
            registry,
            "facility-inspection",
            inspection_id,
            {"checks_passed": checks_passed, "score_bp": score},
            actor=actor,
        )
        return transition_record(
            store, registry, "facility-inspection", inspection_id, "completed", actor=actor
        )


def loan_key(
    store: Store,
    registry: SpecRegistry,
    key_id: int,
    *,
    code: str,
    holder_name: str,
    loaned_on: str,
    due_back_on: str,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Loan one copy of a site key, counting it out atomically.

    The key must be active with a copy on the hook: copies out can
    never exceed copies total. The due-back date cannot precede the
    loan date. Creating the loan and incrementing copies out are one
    transaction, so a refused loan leaves the register unchanged.
    """
    require_date("loaned_on", loaned_on)
    require_date("due_back_on", due_back_on)
    if due_back_on < loaned_on:
        raise ValidationError("due_back_on must not be before loaned_on")
    key = get_record(store, registry, "site-key", key_id)
    if str(key["status"]) != "active":
        raise ConflictError(f"site key {key['code']} is {key['status']}, not active")
    if row_int(key, "copies_out") >= row_int(key, "copies_total"):
        raise ConflictError(f"site key {key['code']} has no copy on the hook")
    values: dict[str, object] = {
        "code": code,
        "key_id": key_id,
        "holder_name": holder_name,
        "loaned_on": loaned_on,
        "due_back_on": due_back_on,
    }
    if party_id is not None:
        values["party_id"] = party_id
    with store.transaction():
        loan = create_record(store, registry, "key-loan", values, actor=actor)
        update_record(
            store,
            registry,
            "site-key",
            key_id,
            {"copies_out": row_int(key, "copies_out") + 1},
            actor=actor,
        )
    return loan


def return_key(
    store: Store,
    registry: SpecRegistry,
    loan_id: int,
    *,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return a loaned key copy to the hook, decrementing copies out."""
    require_date("returned_on", returned_on)
    loan = get_record(store, registry, "key-loan", loan_id)
    if str(loan["status"]) != "out":
        raise ConflictError(f"key loan {loan['code']} is {loan['status']}, not out")
    if returned_on < str(loan["loaned_on"]):
        raise ValidationError("returned_on must not be before loaned_on")
    key = get_record(store, registry, "site-key", row_int(loan, "key_id"))
    with store.transaction():
        update_record(
            store, registry, "key-loan", loan_id, {"returned_on": returned_on}, actor=actor
        )
        update_record(
            store,
            registry,
            "site-key",
            row_int(key, "id"),
            {"copies_out": max(0, row_int(key, "copies_out") - 1)},
            actor=actor,
        )
        return transition_record(store, registry, "key-loan", loan_id, "returned", actor=actor)


def report_key_lost(
    store: Store, registry: SpecRegistry, loan_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Write off a loaned copy as lost: total and out both drop by one."""
    loan = get_record(store, registry, "key-loan", loan_id)
    if str(loan["status"]) != "out":
        raise ConflictError(f"key loan {loan['code']} is {loan['status']}, not out")
    key = get_record(store, registry, "site-key", row_int(loan, "key_id"))
    with store.transaction():
        update_record(
            store,
            registry,
            "site-key",
            row_int(key, "id"),
            {
                "copies_total": max(0, row_int(key, "copies_total") - 1),
                "copies_out": max(0, row_int(key, "copies_out") - 1),
            },
            actor=actor,
        )
        return transition_record(store, registry, "key-loan", loan_id, "lost", actor=actor)


def uniform_balance(stock_on_hand: int, outstanding: int) -> int:
    """Garments accounted for: on the shelf plus out on issue."""
    _require_non_negative("stock_on_hand", stock_on_hand)
    _require_non_negative("outstanding", outstanding)
    return stock_on_hand + outstanding


def issue_uniform(
    store: Store,
    registry: SpecRegistry,
    item_id: int,
    *,
    code: str,
    holder_name: str,
    quantity: int,
    issued_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue garments from stock, decrementing the balance atomically.

    The item must be active and hold at least ``quantity`` on hand;
    the issue record and the stock decrement are one transaction, so
    an over-issue leaves both untouched.
    """
    require_date("issued_on", issued_on)
    _require_positive("quantity", quantity)
    item = get_record(store, registry, "uniform-item", item_id)
    if str(item["status"]) != "active":
        raise ConflictError(f"uniform item {item['code']} is {item['status']}, not active")
    if quantity > row_int(item, "stock_on_hand"):
        raise ConflictError(
            f"uniform item {item['code']} holds {item['stock_on_hand']}, "
            f"cannot issue {quantity}"
        )
    with store.transaction():
        issue = create_record(
            store,
            registry,
            "uniform-issue",
            {
                "code": code,
                "item_id": item_id,
                "holder_name": holder_name,
                "quantity": quantity,
                "issued_on": issued_on,
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "uniform-item",
            item_id,
            {"stock_on_hand": row_int(item, "stock_on_hand") - quantity},
            actor=actor,
        )
    return issue


def return_uniform(
    store: Store,
    registry: SpecRegistry,
    issue_id: int,
    *,
    quantity: int,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return garments to stock; partial returns keep the issue open.

    Returned quantity accumulates against the issued quantity and
    can never exceed it. Stock rises by exactly the returned count,
    and the issue moves to ``partially_returned`` or ``returned``
    in the same transaction.
    """
    require_date("returned_on", returned_on)
    _require_positive("quantity", quantity)
    issue = get_record(store, registry, "uniform-issue", issue_id)
    if str(issue["status"]) not in ("issued", "partially_returned"):
        raise ConflictError(f"uniform issue {issue['code']} is {issue['status']}, not open")
    if returned_on < str(issue["issued_on"]):
        raise ValidationError("returned_on must not be before issued_on")
    returned = row_int(issue, "returned_quantity") + quantity
    if returned > row_int(issue, "quantity"):
        raise ValidationError(
            f"return of {quantity} exceeds outstanding "
            f"{row_int(issue, 'quantity') - row_int(issue, 'returned_quantity')} "
            f"on issue {issue['code']}"
        )
    item = get_record(store, registry, "uniform-item", row_int(issue, "item_id"))
    target = "returned" if returned == row_int(issue, "quantity") else "partially_returned"
    with store.transaction():
        update_record(
            store,
            registry,
            "uniform-issue",
            issue_id,
            {"returned_quantity": returned, "returned_on": returned_on},
            actor=actor,
        )
        update_record(
            store,
            registry,
            "uniform-item",
            row_int(item, "id"),
            {"stock_on_hand": row_int(item, "stock_on_hand") + quantity},
            actor=actor,
        )
        if str(issue["status"]) == target:
            return get_record(store, registry, "uniform-issue", issue_id)
        return transition_record(store, registry, "uniform-issue", issue_id, target, actor=actor)
