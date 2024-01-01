"""Site services registers, sweep, reports and CLI handlers.

Split from ``test_services_logic`` at the register seam: that file
keeps schedule generation and visit/patrol/inspection scoring, this
one keeps the key and uniform registers, the overdue sweep, the
report read models and the services CLI wiring.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.services_reports import loan_key, overdue_key_loans, report_key_lost, return_key
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_services_specs import seed_base, services_registry, services_store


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
