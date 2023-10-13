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
    assert due_dates(
        starts_on="2027-01-04", frequency_days=7, through_on="2027-01-25"
    ) == ("2027-01-04", "2027-01-11", "2027-01-18", "2027-01-25")
    # Through date between occurrences stops at the last due one.
    assert due_dates(
        starts_on="2027-01-04", frequency_days=7, through_on="2027-01-24"
    ) == ("2027-01-04", "2027-01-11", "2027-01-18")
    # Through before the start is a clean no-op.
    assert due_dates(starts_on="2027-01-04", frequency_days=7, through_on="2027-01-03") == ()
    # Daily pest checks across a month boundary.
    assert due_dates(
        starts_on="2027-01-30", frequency_days=2, through_on="2027-02-03"
    ) == ("2027-01-30", "2027-02-01", "2027-02-03")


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
