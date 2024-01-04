"""Site services registers, sweep, reports and CLI handlers.

Split from ``test_services_logic`` at the register seam: that file
keeps schedule generation and visit/patrol/inspection scoring, this
one keeps the key and uniform registers, the overdue sweep, the
report read models and the services CLI wiring.
"""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.cli_services import SERVICES_COMMAND_PERMISSIONS, add_services_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.services import (
    complete_patrol,
    complete_visit,
    generate_due_visits,
    mark_visit_missed,
)
from sortmark.services_reports import (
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
    uniform_balances,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_services_specs import (
    seed_base,
    seed_schedule,
    seed_uniform_item,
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
