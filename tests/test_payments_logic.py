import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.payments import (
    OpenInvoice,
    ageing_bucket,
    ageing_buckets,
    allocate_oldest_first,
    days_overdue,
    due_date,
    outstanding_cents,
)

INVOICES = [
    OpenInvoice(invoice_id=2, issued_on="2026-11-01", outstanding_cents=30_000),
    OpenInvoice(invoice_id=1, issued_on="2026-10-01", outstanding_cents=50_000),
    OpenInvoice(invoice_id=3, issued_on="2026-12-01", outstanding_cents=20_000),
]


def test_allocate_oldest_first_exact() -> None:
    result = allocate_oldest_first(65_000, INVOICES)
    assert [(a.invoice_id, a.allocated_cents, a.remaining_cents) for a in result.allocations] == [
        (1, 50_000, 0),
        (2, 15_000, 15_000),
    ]
    assert result.allocated_cents == 65_000
    assert result.unallocated_cents == 0


def test_allocate_partial_and_overpayment() -> None:
    partial = allocate_oldest_first(10_000, INVOICES)
    assert [(a.invoice_id, a.allocated_cents, a.remaining_cents) for a in partial.allocations] == [
        (1, 10_000, 40_000)
    ]
    assert partial.unallocated_cents == 0
    over = allocate_oldest_first(120_000, INVOICES)
    assert [a.invoice_id for a in over.allocations] == [1, 2, 3]
    assert over.allocated_cents == 100_000
    assert over.unallocated_cents == 20_000
    none_open = allocate_oldest_first(7_500, [])
    assert none_open.allocations == ()
    assert none_open.unallocated_cents == 7_500
    with pytest.raises(ValidationError):
        allocate_oldest_first(0, INVOICES)
    with pytest.raises(ValidationError):
        allocate_oldest_first(-100, INVOICES)


def test_allocate_ties_and_zero_balances() -> None:
    invoices = [
        OpenInvoice(9, "2026-11-01", 5_000),
        OpenInvoice(4, "2026-11-01", 5_000),
        OpenInvoice(7, "2026-10-01", 0),
    ]
    result = allocate_oldest_first(6_000, invoices)
    assert [(a.invoice_id, a.allocated_cents) for a in result.allocations] == [
        (4, 5_000),
        (9, 1_000),
    ]


def test_outstanding_cents_exact_and_errors() -> None:
    assert outstanding_cents(100_000, 30_000, 12_000) == 58_000
    assert outstanding_cents(100_000, 100_000) == 0
    assert outstanding_cents(0, 0) == 0
    with pytest.raises(ConflictError):
        outstanding_cents(100_000, 90_000, 20_000)
    with pytest.raises(ValidationError):
        outstanding_cents(100_000, -1)


def test_due_date_and_days_overdue() -> None:
    assert due_date("2026-12-01") == "2026-12-31"
    assert due_date("2026-12-01", 0) == "2026-12-01"
    assert due_date("2024-02-01", 30) == "2024-03-02"
    assert days_overdue("2026-11-01", "2026-12-31") == 30
    assert days_overdue("2026-11-01", "2026-12-01") == 0
    assert days_overdue("2026-11-01", "2026-11-15") == -16
    assert days_overdue("2026-11-01", "2026-11-20", terms_days=14) == 5
    with pytest.raises(ValidationError):
        due_date("2026-12-01", -1)
    with pytest.raises(ValidationError):
        days_overdue("not-a-date", "2026-12-31")


def test_ageing_bucket_boundaries() -> None:
    assert ageing_bucket(-5) == "current"
    assert ageing_bucket(0) == "current"
    assert ageing_bucket(1) == "1_30"
    assert ageing_bucket(30) == "1_30"
    assert ageing_bucket(31) == "31_60"
    assert ageing_bucket(60) == "31_60"
    assert ageing_bucket(61) == "61_90"
    assert ageing_bucket(90) == "61_90"
    assert ageing_bucket(91) == "over_90"


def test_ageing_buckets_exact() -> None:
    invoices = [
        OpenInvoice(1, "2026-12-15", 10_000),
        OpenInvoice(2, "2026-11-15", 20_000),
        OpenInvoice(3, "2026-10-20", 30_000),
        OpenInvoice(4, "2026-09-15", 40_000),
        OpenInvoice(5, "2026-08-01", 50_000),
        OpenInvoice(6, "2026-08-01", 0),
    ]
    assert ageing_buckets(invoices, as_of="2026-12-31") == {
        "current": 10_000,
        "1_30": 20_000,
        "31_60": 30_000,
        "61_90": 40_000,
        "over_90": 50_000,
    }
    assert ageing_buckets([], as_of="2026-12-31") == {
        "current": 0,
        "1_30": 0,
        "31_60": 0,
        "61_90": 0,
        "over_90": 0,
    }
