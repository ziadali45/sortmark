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
