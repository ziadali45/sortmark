import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.cli_services import SERVICES_COMMAND_PERMISSIONS, add_services_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.services import (
    complete_inspection,
    complete_patrol,
    complete_visit,
    days_overdue,
    due_dates,
    generate_due_visits,
    inspection_grade,
    inspection_score_bp,
    mark_visit_missed,
    missed_visit_credit,
    next_due_after,
    patrol_coverage_bp,
    visit_score_bp,
)
from sortmark.services_reports import (
    inspection_summary,
    issue_uniform,
    loan_key,
    overdue_key_loans,
    overdue_visits,
    patrol_coverage_summary,
    report_key_lost,
    return_key,
    return_uniform,
    schedule_performance,
    service_credit_totals,
    sweep_services,
    uniform_balance,
    uniform_balances,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_services_specs import (
    seed_base,
    seed_schedule,
    seed_uniform_item,
    seed_visit,
    services_registry,
    services_store,
)


@pytest.fixture()
def registry() -> SpecRegistry:
    return services_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = services_store(tmp_path / "services.db")
    yield opened
    opened.close()


def test_due_dates_weekly_exact() -> None:
    assert due_dates(starts_on="2027-01-04", frequency_days=7, through_on="2027-01-25") == (
        "2027-01-04",
        "2027-01-11",
        "2027-01-18",
        "2027-01-25",
    )
    # Through date between occurrences stops at the last due one.
    assert due_dates(starts_on="2027-01-04", frequency_days=7, through_on="2027-01-24") == (
        "2027-01-04",
        "2027-01-11",
        "2027-01-18",
    )
    # Through before the start is a clean no-op.
    assert due_dates(starts_on="2027-01-04", frequency_days=7, through_on="2027-01-03") == ()
    # Daily pest checks across a month boundary.
    assert due_dates(starts_on="2027-01-30", frequency_days=2, through_on="2027-02-03") == (
        "2027-01-30",
        "2027-02-01",
        "2027-02-03",
    )


def test_due_dates_end_cap_inclusive() -> None:
    assert due_dates(
        starts_on="2027-01-04",
        frequency_days=7,
        through_on="2027-03-01",
        ends_on="2027-01-18",
    ) == ("2027-01-04", "2027-01-11", "2027-01-18")
    # End between occurrences caps before it.
    assert due_dates(
        starts_on="2027-01-04",
        frequency_days=7,
        through_on="2027-03-01",
        ends_on="2027-01-17",
    ) == ("2027-01-04", "2027-01-11")
    with pytest.raises(ValidationError):
        due_dates(
            starts_on="2027-01-04",
            frequency_days=7,
            through_on="2027-02-01",
            ends_on="2027-01-01",
        )
    with pytest.raises(ValidationError):
        due_dates(starts_on="2027-01-04", frequency_days=0, through_on="2027-02-01")


def test_next_due_after_exact() -> None:
    assert (
        next_due_after(starts_on="2027-01-04", frequency_days=7, after_on="2027-01-03")
        == "2027-01-04"
    )
    # Strictly after: on an occurrence, the next is a week later.
    assert (
        next_due_after(starts_on="2027-01-04", frequency_days=7, after_on="2027-01-11")
        == "2027-01-18"
    )
    assert (
        next_due_after(starts_on="2027-01-04", frequency_days=7, after_on="2027-01-13")
        == "2027-01-18"
    )
    # Far future computed arithmetically: 2027-01-04 + 52*7 days.
    assert (
        next_due_after(starts_on="2027-01-04", frequency_days=7, after_on="2028-01-03")
        == "2028-01-10"
    )
    # Past the end date there is no next occurrence.
    assert (
        next_due_after(
            starts_on="2027-01-04",
            frequency_days=7,
            after_on="2027-01-18",
            ends_on="2027-01-20",
        )
        == ""
    )
    assert (
        next_due_after(
            starts_on="2027-01-04",
            frequency_days=7,
            after_on="2027-01-11",
            ends_on="2027-01-18",
        )
        == "2027-01-18"
    )


def test_visit_score_exact_values() -> None:
    assert visit_score_bp(tasks_done=12, tasks_total=12) == 10000
    assert visit_score_bp(tasks_done=0, tasks_total=12) == 0
    # 9/12 = 7500 bp exactly.
    assert visit_score_bp(tasks_done=9, tasks_total=12) == 7500
    # 2/3 = 6666.66.. bp, half-up to 6667.
    assert visit_score_bp(tasks_done=2, tasks_total=3) == 6667
    # 1/8 = 1250 bp; one day late past 1 grace day at 500 bp/day.
    assert (
        visit_score_bp(
            tasks_done=1,
            tasks_total=8,
            days_late=2,
            grace_days=1,
            late_penalty_bp_per_day=500,
        )
        == 750
    )
    # Inside grace there is no penalty.
    assert (
        visit_score_bp(
            tasks_done=12,
            tasks_total=12,
            days_late=1,
            grace_days=1,
            late_penalty_bp_per_day=500,
        )
        == 10000
    )
    # Penalty never drives the score below zero.
    assert (
        visit_score_bp(
            tasks_done=1,
            tasks_total=12,
            days_late=30,
            grace_days=0,
            late_penalty_bp_per_day=500,
        )
        == 0
    )
    with pytest.raises(ValidationError):
        visit_score_bp(tasks_done=13, tasks_total=12)
    with pytest.raises(ValidationError):
        visit_score_bp(tasks_done=1, tasks_total=0)


def test_missed_visit_credit_exact_values() -> None:
    # Fee 45000, flat 1000 bp + 2 chargeable days at 250 = 1500 bp,
    # which is exactly 6750 cents.
    credit = missed_visit_credit(
        visit_fee_cents=45000,
        credit_rate_bp=1000,
        credit_per_day_bp=250,
        days_overdue=3,
        grace_days=1,
    )
    assert credit.days_overdue == 3
    assert credit.chargeable_days == 2
    assert credit.rate_bp == 1500
    assert credit.amount_cents == 6750
    # Inside grace: no credit at all.
    inside = missed_visit_credit(
        visit_fee_cents=45000,
        credit_rate_bp=1000,
        credit_per_day_bp=250,
        days_overdue=1,
        grace_days=1,
    )
    assert inside.chargeable_days == 0
    assert inside.rate_bp == 0
    assert inside.amount_cents == 0
    # Rate caps at 10000 bp: credit never exceeds the fee.
    capped = missed_visit_credit(
        visit_fee_cents=45000,
        credit_rate_bp=9000,
        credit_per_day_bp=1000,
        days_overdue=10,
        grace_days=0,
    )
    assert capped.rate_bp == 10000
    assert capped.amount_cents == 45000
    # Half-up once: 9999 cents at 3333 bp = 3332.6667 -> 3333.
    odd = missed_visit_credit(
        visit_fee_cents=9999,
        credit_rate_bp=3333,
        credit_per_day_bp=0,
        days_overdue=1,
    )
    assert odd.amount_cents == 3333
    with pytest.raises(ValidationError):
        missed_visit_credit(
            visit_fee_cents=-1, credit_rate_bp=1000, credit_per_day_bp=0, days_overdue=1
        )
    with pytest.raises(ValidationError):
        missed_visit_credit(
            visit_fee_cents=45000, credit_rate_bp=10001, credit_per_day_bp=0, days_overdue=1
        )


def test_patrol_coverage_and_inspection_exact() -> None:
    assert patrol_coverage_bp(14, 14) == 10000
    assert patrol_coverage_bp(0, 14) == 0
    # 11/14 = 7857.14.. bp, floored to 7857 (never overstated).
    assert patrol_coverage_bp(11, 14) == 7857
    # 2/3 coverage floors to 6666, unlike half-up visit scores.
    assert patrol_coverage_bp(2, 3) == 6666
    with pytest.raises(ValidationError):
        patrol_coverage_bp(15, 14)
    with pytest.raises(ValidationError):
        patrol_coverage_bp(1, 0)
    # 37/40 = 9250 bp exactly; 2/3 rounds half-up to 6667.
    assert inspection_score_bp(37, 40) == 9250
    assert inspection_score_bp(2, 3) == 6667
    assert inspection_score_bp(0, 40) == 0
    with pytest.raises(ValidationError):
        inspection_score_bp(41, 40)


def test_inspection_grade_bands() -> None:
    assert inspection_grade(10000) == "A"
    assert inspection_grade(9000) == "A"
    assert inspection_grade(8999) == "B"
    assert inspection_grade(7500) == "B"
    assert inspection_grade(7499) == "C"
    assert inspection_grade(6000) == "C"
    assert inspection_grade(5999) == "D"
    assert inspection_grade(4000) == "D"
    assert inspection_grade(3999) == "E"
    assert inspection_grade(0) == "E"
    with pytest.raises(ValidationError):
        inspection_grade(10001)


def test_days_overdue_and_uniform_balance() -> None:
    assert days_overdue("2027-01-04", "2027-01-04") == 0
    assert days_overdue("2027-01-04", "2027-01-03") == 0
    assert days_overdue("2027-01-04", "2027-01-11") == 7
    assert days_overdue("2027-01-30", "2027-02-02") == 3
    assert uniform_balance(17, 3) == 20
    assert uniform_balance(0, 0) == 0
    with pytest.raises(ValidationError):
        uniform_balance(-1, 3)


def test_generate_due_visits_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    result = generate_due_visits(
        store,
        registry,
        row_int(schedule, "id"),
        through_on="2027-01-20",
        code_prefix="CLN",
    )
    assert result["created"] == 3
    visits = result["visits"]
    assert isinstance(visits, list)
    assert [v["code"] for v in visits] == ["CLN-20270104", "CLN-20270111", "CLN-20270118"]
    assert [v["due_on"] for v in visits] == ["2027-01-04", "2027-01-11", "2027-01-18"]
    assert all(v["tasks_total"] == 12 for v in visits)
    assert all(v["status"] == "scheduled" for v in visits)
    updated = result["schedule"]
    assert isinstance(updated, dict)
    assert updated["next_due_on"] == "2027-01-25"
    # Re-running through the same date creates nothing new.
    again = generate_due_visits(
        store,
        registry,
        row_int(schedule, "id"),
        through_on="2027-01-20",
        code_prefix="CLN",
    )
    assert again["created"] == 0
    assert len(list_records(store, registry, "service-visit")) == 3
    # Extending the horizon adds only the new occurrence.
    extended = generate_due_visits(
        store,
        registry,
        row_int(schedule, "id"),
        through_on="2027-01-25",
        code_prefix="CLN",
    )
    assert extended["created"] == 1
    assert len(list_records(store, registry, "service-visit")) == 4


def test_generate_visits_ends_schedule(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = create_record(
        store,
        registry,
        "service-schedule",
        {
            "code": "PEST-FORT",
            "facility_id": ids["facility_id"],
            "kind": "pest_control",
            "area": "bale store",
            "frequency_days": 14,
            "starts_on": "2027-01-01",
            "ends_on": "2027-01-29",
            "next_due_on": "2027-01-01",
            "tasks_per_visit": 6,
        },
    )
    result = generate_due_visits(
        store, registry, row_int(schedule, "id"), through_on="2027-02-15", code_prefix="PEST"
    )
    assert result["created"] == 3
    updated = result["schedule"]
    assert isinstance(updated, dict)
    assert updated["status"] == "ended"
    with pytest.raises(ConflictError):
        generate_due_visits(
            store,
            registry,
            row_int(schedule, "id"),
            through_on="2027-03-01",
            code_prefix="PEST",
        )


def test_generate_visits_paused_refused(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    transition_record(store, registry, "service-schedule", row_int(schedule, "id"), "paused")
    with pytest.raises(ConflictError):
        generate_due_visits(
            store,
            registry,
            row_int(schedule, "id"),
            through_on="2027-01-20",
            code_prefix="CLN",
        )
    assert list_records(store, registry, "service-visit") == []


def test_generate_visits_code_clash_rolls_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    other = seed_schedule(store, registry, ids, code="CLN-OTHER")
    # A visit on another schedule already owns the second code.
    seed_visit(store, registry, row_int(other, "id"), code="CLN-20270111")
    with pytest.raises(ConflictError):
        generate_due_visits(
            store,
            registry,
            row_int(schedule, "id"),
            through_on="2027-01-20",
            code_prefix="CLN",
        )
    # The first generated visit rolled back with the clash.
    visits = list_records(store, registry, "service-visit")
    assert [v["code"] for v in visits] == ["CLN-20270111"]
    unchanged = get_record(store, registry, "service-schedule", row_int(schedule, "id"))
    assert unchanged["next_due_on"] == "2027-01-04"


def test_complete_visit_scores_and_stores(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    visit = seed_visit(store, registry, row_int(schedule, "id"))
    # Due 2027-01-04, visited 2027-01-06: 2 days late, 1 grace day,
    # so 9/12 = 7500 bp less one 500 bp penalty day = 7000 bp.
    done = complete_visit(
        store,
        registry,
        row_int(visit, "id"),
        visited_on="2027-01-06",
        tasks_done=9,
    )
    assert done["status"] == "completed"
    assert done["visited_on"] == "2027-01-06"
    assert done["tasks_done"] == 9
    assert done["score_bp"] == 7000
    with pytest.raises(ConflictError):
        complete_visit(
            store, registry, row_int(visit, "id"), visited_on="2027-01-07", tasks_done=12
        )


def test_complete_visit_refusals_leave_visit_scheduled(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    visit = seed_visit(store, registry, row_int(schedule, "id"))
    with pytest.raises(ValidationError):
        complete_visit(
            store, registry, row_int(visit, "id"), visited_on="2027-01-04", tasks_done=13
        )
    with pytest.raises(ConflictError):
        complete_visit(
            store, registry, row_int(visit, "id"), visited_on="2027-01-03", tasks_done=12
        )
    unchanged = get_record(store, registry, "service-visit", row_int(visit, "id"))
    assert unchanged["status"] == "scheduled"
    assert unchanged["score_bp"] == 0
    assert unchanged["visited_on"] == ""


def test_complete_waste_round_records_kg(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = create_record(
        store,
        registry,
        "service-schedule",
        {
            "code": "WASTE-DAILY",
            "facility_id": ids["facility_id"],
            "kind": "waste_round",
            "area": "residue bays",
            "frequency_days": 1,
            "starts_on": "2027-01-04",
            "next_due_on": "2027-01-04",
            "tasks_per_visit": 8,
        },
    )
    generated = generate_due_visits(
        store, registry, row_int(schedule, "id"), through_on="2027-01-04", code_prefix="WST"
    )
    visits = generated["visits"]
    assert isinstance(visits, list)
    done = complete_visit(
        store,
        registry,
        row_int(visits[0], "id"),
        visited_on="2027-01-04",
        tasks_done=8,
        collected_kg=1450,
    )
    assert done["collected_kg"] == 1450
    assert done["score_bp"] == 10000


def test_mark_visit_missed_credit_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    visit = seed_visit(store, registry, row_int(schedule, "id"))
    # Due 2027-01-04 with 1 grace day: 2027-01-05 is still inside.
    with pytest.raises(ConflictError):
        mark_visit_missed(store, registry, row_int(visit, "id"), on_date="2027-01-05")
    # On 2027-01-07: 3 days overdue, 2 chargeable, rate 1500 bp of
    # the 45000 cent fee = 6750 cents.
    missed = mark_visit_missed(store, registry, row_int(visit, "id"), on_date="2027-01-07")
    assert missed["status"] == "missed"
    assert missed["credit_cents"] == 6750
    with pytest.raises(ConflictError):
        mark_visit_missed(store, registry, row_int(visit, "id"), on_date="2027-01-08")


def seed_patrol(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "PAT1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "security-patrol",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "route": "perimeter",
            "patrolled_on": "2027-01-04",
            "checkpoints_total": 14,
        },
    )


def test_complete_patrol_coverage_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    patrol = seed_patrol(store, registry, ids)
    # 11 of 14 checkpoints floors to 7857 bp.
    done = complete_patrol(store, registry, row_int(patrol, "id"), checkpoints_hit=11)
    assert done["status"] == "completed"
    assert done["checkpoints_hit"] == 11
    assert done["coverage_bp"] == 7857
    with pytest.raises(ConflictError):
        complete_patrol(store, registry, row_int(patrol, "id"), checkpoints_hit=14)


def test_complete_patrol_refusals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    patrol = seed_patrol(store, registry, ids)
    with pytest.raises(ValidationError):
        complete_patrol(store, registry, row_int(patrol, "id"), checkpoints_hit=15)
    unchanged = get_record(store, registry, "security-patrol", row_int(patrol, "id"))
    assert unchanged["status"] == "planned"
    assert unchanged["coverage_bp"] == 0
    transition_record(store, registry, "security-patrol", row_int(patrol, "id"), "abandoned")
    with pytest.raises(ConflictError):
        complete_patrol(store, registry, row_int(patrol, "id"), checkpoints_hit=14)


def test_complete_inspection_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    inspection = create_record(
        store,
        registry,
        "facility-inspection",
        {
            "code": "INSP1",
            "facility_id": ids["facility_id"],
            "area": "sorting hall",
            "inspected_on": "2027-01-10",
            "checks_total": 40,
        },
    )
    with pytest.raises(ValidationError):
        complete_inspection(store, registry, row_int(inspection, "id"), checks_passed=41)
    # 37 of 40 checks = 9250 bp, grade A.
    done = complete_inspection(store, registry, row_int(inspection, "id"), checks_passed=37)
    assert done["status"] == "completed"
    assert done["checks_passed"] == 37
    assert done["score_bp"] == 9250
    summary = inspection_summary(store, registry)
    assert summary == [
        {
            "inspection_id": row_int(inspection, "id"),
            "code": "INSP1",
            "facility_id": ids["facility_id"],
            "area": "sorting hall",
            "score_bp": 9250,
            "grade": "A",
        }
    ]


def seed_key(
    store: Store, registry: SpecRegistry, ids: dict[str, int], copies: int = 3
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "site-key",
        {
            "code": "KEY-GATE",
            "facility_id": ids["facility_id"],
            "label": "main gate",
            "copies_total": copies,
        },
    )


def test_loan_and_return_key_counts(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    key = seed_key(store, registry, ids)
    loan = loan_key(
        store,
        registry,
        row_int(key, "id"),
        code="LOAN1",
        holder_name="A. Driver",
        loaned_on="2027-01-04",
        due_back_on="2027-01-05",
        party_id=ids["party_id"],
    )
    assert loan["status"] == "out"
    assert loan["party_id"] == ids["party_id"]
    after_loan = get_record(store, registry, "site-key", row_int(key, "id"))
    assert after_loan["copies_out"] == 1
    assert after_loan["copies_total"] == 3
    returned = return_key(store, registry, row_int(loan, "id"), returned_on="2027-01-05")
    assert returned["status"] == "returned"
    assert returned["returned_on"] == "2027-01-05"
    after_return = get_record(store, registry, "site-key", row_int(key, "id"))
    assert after_return["copies_out"] == 0
    with pytest.raises(ConflictError):
        return_key(store, registry, row_int(loan, "id"), returned_on="2027-01-06")


def test_loan_key_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    key = seed_key(store, registry, ids, copies=1)
    loan_key(
        store,
        registry,
        row_int(key, "id"),
        code="LOAN1",
        holder_name="A. Driver",
        loaned_on="2027-01-04",
        due_back_on="2027-01-05",
    )
    # The only copy is out: a second loan is refused, nothing changes.
    with pytest.raises(ConflictError):
        loan_key(
            store,
            registry,
            row_int(key, "id"),
            code="LOAN2",
            holder_name="B. Picker",
            loaned_on="2027-01-04",
            due_back_on="2027-01-05",
        )
    # A duplicate loan code rolls back the copies-out increment too.
    other = create_record(
        store,
        registry,
        "site-key",
        {
            "code": "KEY-YARD",
            "facility_id": ids["facility_id"],
            "label": "yard gate",
            "copies_total": 2,
        },
    )
    with pytest.raises(ConflictError):
        loan_key(
            store,
            registry,
            row_int(other, "id"),
            code="LOAN1",
            holder_name="B. Picker",
            loaned_on="2027-01-04",
            due_back_on="2027-01-05",
        )
    assert get_record(store, registry, "site-key", row_int(other, "id"))["copies_out"] == 0
    assert len(list_records(store, registry, "key-loan")) == 1
    with pytest.raises(ValidationError):
        loan_key(
            store,
            registry,
            row_int(other, "id"),
            code="LOAN3",
            holder_name="B. Picker",
            loaned_on="2027-01-05",
            due_back_on="2027-01-04",
        )


def test_report_key_lost_and_overdue_loans(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    key = seed_key(store, registry, ids)
    first = loan_key(
        store,
        registry,
        row_int(key, "id"),
        code="LOAN1",
        holder_name="A. Driver",
        loaned_on="2027-01-04",
        due_back_on="2027-01-05",
    )
    second = loan_key(
        store,
        registry,
        row_int(key, "id"),
        code="LOAN2",
        holder_name="B. Picker",
        loaned_on="2027-01-04",
        due_back_on="2027-01-08",
    )
    # On 2027-01-09 the first loan is 4 days overdue, second 1 day.
    overdue = overdue_key_loans(store, registry, on_date="2027-01-09")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [
        ("LOAN1", 4),
        ("LOAN2", 1),
    ]
    assert overdue_key_loans(store, registry, on_date="2027-01-05") == []
    lost = report_key_lost(store, registry, row_int(first, "id"))
    assert lost["status"] == "lost"
    after = get_record(store, registry, "site-key", row_int(key, "id"))
    assert after["copies_total"] == 2
    assert after["copies_out"] == 1
    assert [row["code"] for row in overdue_key_loans(store, registry, on_date="2027-01-09")] == [
        "LOAN2"
    ]
    with pytest.raises(ConflictError):
        report_key_lost(store, registry, row_int(first, "id"))
    return_key(store, registry, row_int(second, "id"), returned_on="2027-01-09")
    assert get_record(store, registry, "site-key", row_int(key, "id"))["copies_out"] == 0


def test_issue_and_return_uniform_balance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_uniform_item(store, registry, ids)
    issue = issue_uniform(
        store,
        registry,
        row_int(item, "id"),
        code="ISS1",
        holder_name="J. Picker",
        quantity=3,
        issued_on="2027-01-04",
    )
    assert issue["status"] == "issued"
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 17
    partial = return_uniform(
        store, registry, row_int(issue, "id"), quantity=1, returned_on="2027-01-20"
    )
    assert partial["status"] == "partially_returned"
    assert partial["returned_quantity"] == 1
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 18
    # A second partial return keeps the same status and accumulates.
    again = return_uniform(
        store, registry, row_int(issue, "id"), quantity=1, returned_on="2027-01-21"
    )
    assert again["status"] == "partially_returned"
    assert again["returned_quantity"] == 2
    done = return_uniform(
        store, registry, row_int(issue, "id"), quantity=1, returned_on="2027-01-22"
    )
    assert done["status"] == "returned"
    assert done["returned_quantity"] == 3
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 20
    with pytest.raises(ConflictError):
        return_uniform(store, registry, row_int(issue, "id"), quantity=1, returned_on="2027-01-23")


def test_uniform_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_uniform_item(store, registry, ids)
    # Over-issue: stock 20, asking 21 leaves stock and issues untouched.
    with pytest.raises(ConflictError):
        issue_uniform(
            store,
            registry,
            row_int(item, "id"),
            code="ISS1",
            holder_name="J. Picker",
            quantity=21,
            issued_on="2027-01-04",
        )
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 20
    assert list_records(store, registry, "uniform-issue") == []
    issue = issue_uniform(
        store,
        registry,
        row_int(item, "id"),
        code="ISS1",
        holder_name="J. Picker",
        quantity=2,
        issued_on="2027-01-04",
    )
    # Returning more than outstanding is refused before any write.
    with pytest.raises(ValidationError):
        return_uniform(store, registry, row_int(issue, "id"), quantity=3, returned_on="2027-01-20")
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 18
    unchanged = get_record(store, registry, "uniform-issue", row_int(issue, "id"))
    assert unchanged["returned_quantity"] == 0
    assert unchanged["status"] == "issued"
    # Duplicate issue code rolls back the stock decrement.
    with pytest.raises(ConflictError):
        issue_uniform(
            store,
            registry,
            row_int(item, "id"),
            code="ISS1",
            holder_name="K. Sorter",
            quantity=1,
            issued_on="2027-01-05",
        )
    assert get_record(store, registry, "uniform-item", row_int(item, "id"))["stock_on_hand"] == 18
    with pytest.raises(ValidationError):
        issue_uniform(
            store,
            registry,
            row_int(item, "id"),
            code="ISS2",
            holder_name="K. Sorter",
            quantity=0,
            issued_on="2027-01-05",
        )


def test_sweep_services_marks_missed_with_credits(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    generate_due_visits(
        store, registry, row_int(schedule, "id"), through_on="2027-01-18", code_prefix="CLN"
    )
    visits = list_records(store, registry, "service-visit")
    complete_visit(
        store, registry, row_int(visits[0], "id"), visited_on="2027-01-04", tasks_done=12
    )
    # On 2027-01-14: the 01-11 visit is 3 days overdue (2 chargeable,
    # credit 6750); the 01-18 visit is not yet due.
    result = sweep_services(store, registry, on_date="2027-01-14")
    assert result["missed"] == 1
    assert result["credit_cents"] == 6750
    statuses = {v["code"]: v["status"] for v in list_records(store, registry, "service-visit")}
    assert statuses == {
        "CLN-20270104": "completed",
        "CLN-20270111": "missed",
        "CLN-20270118": "scheduled",
    }
    # A second sweep the same day marks nothing new.
    again = sweep_services(store, registry, on_date="2027-01-14")
    assert again["missed"] == 0
    assert again["credit_cents"] == 0
    overdue = overdue_visits(store, registry, on_date="2027-01-20")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [("CLN-20270118", 2)]


def test_schedule_performance_and_credit_totals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    generate_due_visits(
        store, registry, row_int(schedule, "id"), through_on="2027-01-25", code_prefix="CLN"
    )
    visits = list_records(store, registry, "service-visit")
    complete_visit(
        store, registry, row_int(visits[0], "id"), visited_on="2027-01-04", tasks_done=12
    )
    complete_visit(store, registry, row_int(visits[1], "id"), visited_on="2027-01-11", tasks_done=9)
    mark_visit_missed(store, registry, row_int(visits[2], "id"), on_date="2027-01-21")
    rows = schedule_performance(store, registry)
    assert len(rows) == 1
    row = rows[0]
    assert row["code"] == "CLN-WEEKLY"
    assert row["kind"] == "cleaning"
    assert row["party_id"] == ids["party_id"]
    assert row["scheduled"] == 1
    assert row["completed"] == 2
    assert row["missed"] == 1
    # 2 of 3 settled completed floors to 6666 bp.
    assert row["completion_bp"] == 6666
    # Mean of 10000 and 7500 = 8750 bp exactly.
    assert row["mean_score_bp"] == 8750
    # Missed 01-18 on 01-21: 2 chargeable days, credit 6750 cents.
    assert row["credit_cents"] == 6750
    assert row["collected_kg"] == 0
    totals = service_credit_totals(store, registry)
    assert totals == [{"party_id": ids["party_id"], "missed_visits": 1, "credit_cents": 6750}]


def test_patrol_and_uniform_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    first = seed_patrol(store, registry, ids)
    complete_patrol(store, registry, row_int(first, "id"), checkpoints_hit=11)
    second = seed_patrol(store, registry, ids, code="PAT2")
    complete_patrol(store, registry, row_int(second, "id"), checkpoints_hit=14)
    seed_patrol(store, registry, ids, code="PAT3")
    # Checkpoint-weighted: (11+14)/(14+14) = 25/28 floors to 8928 bp.
    assert patrol_coverage_summary(store, registry) == [
        {
            "facility_id": ids["facility_id"],
            "patrols": 2,
            "checkpoints_hit": 25,
            "checkpoints_total": 28,
            "coverage_bp": 8928,
        }
    ]
    item = seed_uniform_item(store, registry, ids)
    issue = issue_uniform(
        store,
        registry,
        row_int(item, "id"),
        code="ISS1",
        holder_name="J. Picker",
        quantity=16,
        issued_on="2027-01-04",
    )
    return_uniform(store, registry, row_int(issue, "id"), quantity=1, returned_on="2027-01-20")
    # Stock 20-16+1 = 5 (at reorder level), outstanding 15, shelf
    # value 5 x 1250 = 6250 cents.
    assert uniform_balances(store, registry) == [
        {
            "item_id": row_int(item, "id"),
            "code": "UNI-HIVIS-M",
            "garment": "hi-vis vest",
            "size": "M",
            "stock_on_hand": 5,
            "outstanding": 15,
            "accounted": 20,
            "low_stock": True,
            "shelf_value_cents": 6250,
        }
    ]


def test_services_command_permissions() -> None:
    assert SERVICES_COMMAND_PERMISSIONS == {
        "generate-due-visits": "services.write",
        "complete-visit": "services.write",
        "miss-visit": "services.write",
        "complete-patrol": "services.write",
        "complete-facility-inspection": "services.write",
        "loan-key": "services.write",
        "return-key": "services.write",
        "report-key-lost": "services.write",
        "issue-uniform": "services.write",
        "return-uniform": "services.write",
        "sweep-services": "services.write",
        "services-report": "report.view",
    }


def test_services_cli_handlers(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_services_commands(subparsers)
    args = parser.parse_args(
        [
            "generate-due-visits",
            "--schedule-id",
            str(schedule["id"]),
            "--through-on",
            "2027-01-11",
            "--code-prefix",
            "CLN",
        ]
    )
    args.actor = "cli"
    result = args.handler(store, registry, args)
    assert result["created"] == 2
    report_args = parser.parse_args(["services-report", "--on", "2027-01-20"])
    report_args.actor = "cli"
    report = report_args.handler(store, registry, report_args)
    assert sorted(report) == [
        "inspections",
        "overdue_key_loans",
        "overdue_visits",
        "patrol_coverage",
        "schedule_performance",
        "service_credits",
        "uniform_balances",
    ]
    assert [row["code"] for row in report["overdue_visits"]] == [
        "CLN-20270104",
        "CLN-20270111",
    ]
    sweep_args = parser.parse_args(["sweep-services", "--on", "2027-01-20"])
    sweep_args.actor = "cli"
    swept = sweep_args.handler(store, registry, sweep_args)
    assert swept["missed"] == 2
    # 01-04 visit: 15 chargeable days, rate capped path 1000+15*250
    # = 4750 bp of 45000 = 21375. 01-11 visit: 8 chargeable days,
    # rate 3000 bp of 45000 = 13500. Total 34875 cents.
    assert swept["credit_cents"] == 34875
