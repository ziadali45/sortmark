"""Site services registers, sweep, reports and CLI handlers.

Split from ``test_services_logic`` at the register seam: that file
keeps schedule generation and visit/patrol/inspection scoring, this
one keeps the key and uniform registers, the overdue sweep, the
report read models and the services CLI wiring.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.errors import ConflictError
from sortmark.records import create_record, get_record, row_int
from sortmark.services_reports import loan_key, return_key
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
