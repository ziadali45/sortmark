import pytest

from sortmark.allocations import (
    OpenInvoice,
    ageing_bucket,
    ageing_buckets,
    allocate_oldest_first,
    days_overdue,
    due_date,
    outstanding_cents,
)
from sortmark.app import build_registry
from sortmark.commercial_reports import (
    credit_notes_outstanding,
    payments_by_method,
    receivables_ageing,
)
from sortmark.errors import ConflictError, NotFoundError, ValidationError
from sortmark.payments import (
    allocate_payment,
    apply_credit_note,
    invoice_outstanding,
    open_invoices,
)
from sortmark.records import create_record, get_record
from sortmark.schema_commercial import COMMERCIAL_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record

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


@pytest.fixture()
def cregistry(store: Store) -> SpecRegistry:
    registry = build_registry()
    store.migrate(COMMERCIAL_MIGRATIONS)
    return registry


def make_invoice(
    store: Store,
    registry: SpecRegistry,
    code: str,
    party_id: int,
    total_cents: int,
    issued_on: str,
    *,
    issue: bool = True,
) -> int:
    invoice = create_record(
        store,
        registry,
        "invoice",
        {
            "code": code,
            "party_id": party_id,
            "amount_cents": total_cents,
            "total_cents": total_cents,
            "issued_on": issued_on,
        },
    )
    invoice_id = int(str(invoice["id"]))
    if issue:
        transition_record(store, registry, "invoice", invoice_id, "issued")
    return invoice_id


def seed_invoices(store: Store, registry: SpecRegistry) -> dict[str, int]:
    party = create_record(
        store, registry, "party", {"code": "BUYER1", "name": "Repro", "kind": "buyer"}
    )
    other = create_record(
        store, registry, "party", {"code": "BUYER2", "name": "Other", "kind": "buyer"}
    )
    party_id = int(str(party["id"]))
    return {
        "party_id": party_id,
        "inv_a": make_invoice(store, registry, "INV-A", party_id, 50_000, "2026-10-01"),
        "inv_b": make_invoice(store, registry, "INV-B", party_id, 30_000, "2026-11-01"),
        "inv_draft": make_invoice(
            store, registry, "INV-D", party_id, 99_999, "2026-09-01", issue=False
        ),
        "inv_other": make_invoice(
            store, registry, "INV-X", int(str(other["id"])), 40_000, "2026-09-15"
        ),
    }


def test_allocate_payment_store_oldest_first(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    open_now = open_invoices(store, ids["party_id"])
    assert [(inv.invoice_id, inv.outstanding_cents) for inv in open_now] == [
        (ids["inv_a"], 50_000),
        (ids["inv_b"], 30_000),
    ]
    result = allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-DEC",
        party_id=ids["party_id"],
        amount_cents=65_000,
        received_on="2026-12-20",
        reference="BACS-1",
    )
    assert result["allocated_cents"] == 65_000
    assert result["unallocated_cents"] == 0
    assert result["unallocated_payment"] is None
    allocations = result["allocations"]
    assert isinstance(allocations, list)
    assert [row["code"] for row in allocations] == [
        f"PAY-DEC-{ids['inv_a']}",
        f"PAY-DEC-{ids['inv_b']}",
    ]
    assert [row["allocated_cents"] for row in allocations] == [50_000, 15_000]
    assert all(row["status"] == "allocated" for row in allocations)
    assert get_record(store, cregistry, "invoice", ids["inv_a"])["status"] == "paid"
    assert get_record(store, cregistry, "invoice", ids["inv_b"])["status"] == "issued"
    assert invoice_outstanding(store, ids["inv_a"]) == 0
    assert invoice_outstanding(store, ids["inv_b"]) == 15_000
    assert invoice_outstanding(store, ids["inv_other"]) == 40_000
    with pytest.raises(NotFoundError):
        invoice_outstanding(store, 999_999)


def test_allocate_payment_unallocated_remainder(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-DEC",
        party_id=ids["party_id"],
        amount_cents=65_000,
        received_on="2026-12-20",
    )
    result = allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-JAN",
        party_id=ids["party_id"],
        amount_cents=20_000,
        method="card",
        received_on="2027-01-10",
    )
    assert result["allocated_cents"] == 15_000
    assert result["unallocated_cents"] == 5_000
    unallocated = result["unallocated_payment"]
    assert isinstance(unallocated, dict)
    assert unallocated["code"] == "PAY-JAN-UNALLOC"
    assert unallocated["status"] == "received"
    assert unallocated["amount_cents"] == 5_000
    assert unallocated["allocated_cents"] == 0
    assert unallocated["method"] == "card"
    assert get_record(store, cregistry, "invoice", ids["inv_b"])["status"] == "paid"
    assert open_invoices(store, ids["party_id"]) == []
    audits = store.query("SELECT action FROM audit_log WHERE entity = 'payment' ORDER BY id")
    # Three allocated payments (create + transition each) and the
    # unallocated remainder (create only): the lifecycle is audited.
    assert [row["action"] for row in audits] == [
        "create",
        "transition",
        "create",
        "transition",
        "create",
        "transition",
        "create",
    ]
    with pytest.raises(ValidationError):
        allocate_payment(
            store,
            cregistry,
            code_prefix="X" * 25,
            party_id=ids["party_id"],
            amount_cents=100,
            received_on="2027-01-11",
        )


def make_credit_note(
    store: Store,
    registry: SpecRegistry,
    code: str,
    party_id: int,
    amount_cents: int,
    *,
    issue: bool = True,
) -> int:
    note = create_record(
        store,
        registry,
        "credit-note",
        {
            "code": code,
            "party_id": party_id,
            "amount_cents": amount_cents,
            "reason": "quality",
            "issued_on": "2026-12-15",
        },
    )
    note_id = int(str(note["id"]))
    if issue:
        transition_record(store, registry, "credit-note", note_id, "issued")
    return note_id


def test_apply_credit_note_partial_then_full(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    note_id = make_credit_note(store, cregistry, "CN1", ids["party_id"], 20_000)
    first = apply_credit_note(store, cregistry, note_id, ids["inv_a"], 12_000)
    assert first["status"] == "partially_applied"
    assert first["applied_cents"] == 12_000
    assert first["applied_now_cents"] == 12_000
    assert first["invoice_outstanding_cents"] == 38_000
    assert first["invoice_id"] == ids["inv_a"]
    second = apply_credit_note(store, cregistry, note_id, ids["inv_a"])
    assert second["status"] == "applied"
    assert second["applied_cents"] == 20_000
    assert second["applied_now_cents"] == 8_000
    assert second["invoice_outstanding_cents"] == 30_000
    assert invoice_outstanding(store, ids["inv_a"]) == 30_000
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, note_id, ids["inv_a"], 100)


def test_apply_credit_note_capped_by_invoice(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    note_id = make_credit_note(store, cregistry, "CN2", ids["party_id"], 40_000)
    result = apply_credit_note(store, cregistry, note_id, ids["inv_b"])
    assert result["applied_now_cents"] == 30_000
    assert result["applied_cents"] == 30_000
    assert result["status"] == "partially_applied"
    assert result["invoice_outstanding_cents"] == 0
    assert get_record(store, cregistry, "invoice", ids["inv_b"])["status"] == "paid"
    assert [inv.invoice_id for inv in open_invoices(store, ids["party_id"])] == [ids["inv_a"]]


def test_apply_credit_note_rejects_bad_applications(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    draft_id = make_credit_note(store, cregistry, "CN-D", ids["party_id"], 5_000, issue=False)
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, draft_id, ids["inv_a"], 100)
    note_id = make_credit_note(store, cregistry, "CN3", ids["party_id"], 5_000)
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, note_id, ids["inv_a"], 5_001)
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, note_id, ids["inv_other"], 100)
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, note_id, ids["inv_draft"], 100)
    big_id = make_credit_note(store, cregistry, "CN4", ids["party_id"], 60_000)
    with pytest.raises(ConflictError):
        apply_credit_note(store, cregistry, big_id, ids["inv_b"], 30_001)
    with pytest.raises(ValidationError):
        apply_credit_note(store, cregistry, note_id, ids["inv_a"], 0)


def test_payments_by_method_report(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-DEC",
        party_id=ids["party_id"],
        amount_cents=65_000,
        received_on="2026-12-20",
    )
    allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-JAN",
        party_id=ids["party_id"],
        amount_cents=20_000,
        method="card",
        received_on="2027-01-10",
    )
    reversed_pay = create_record(
        store,
        cregistry,
        "payment",
        {
            "code": "PAY-REV",
            "party_id": ids["party_id"],
            "amount_cents": 7_777,
            "method": "cash",
            "received_on": "2026-12-21",
        },
    )
    transition_record(store, cregistry, "payment", int(str(reversed_pay["id"])), "reversed")
    rows = {row["method"]: row for row in payments_by_method(store)}
    assert set(rows) == {"bank_transfer", "card"}
    assert rows["bank_transfer"]["payments"] == 2
    assert rows["bank_transfer"]["amount_cents"] == 65_000
    assert rows["bank_transfer"]["allocated_cents"] == 65_000
    assert rows["bank_transfer"]["unallocated_cents"] == 0
    assert rows["card"]["payments"] == 2
    assert rows["card"]["amount_cents"] == 20_000
    assert rows["card"]["allocated_cents"] == 15_000
    assert rows["card"]["unallocated_cents"] == 5_000
    december = payments_by_method(store, period_start="2026-12-01", period_end="2026-12-31")
    assert [row["method"] for row in december] == ["bank_transfer"]
    january = payments_by_method(store, period_start="2027-01-01")
    assert [row["method"] for row in january] == ["card"]


def test_receivables_ageing_report_exact(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    ageing = receivables_ageing(store, as_of="2026-12-31")
    assert ageing == {
        "current": 0,
        "1_30": 30_000,
        "31_60": 0,
        "61_90": 90_000,
        "over_90": 0,
        "total": 120_000,
    }
    party_ageing = receivables_ageing(store, as_of="2026-12-31", party_id=ids["party_id"])
    assert party_ageing["61_90"] == 50_000
    assert party_ageing["1_30"] == 30_000
    assert party_ageing["total"] == 80_000
    allocate_payment(
        store,
        cregistry,
        code_prefix="PAY-PART",
        party_id=ids["party_id"],
        amount_cents=20_000,
        received_on="2026-12-20",
    )
    note_id = make_credit_note(store, cregistry, "CN-AGE", ids["party_id"], 5_000)
    apply_credit_note(store, cregistry, note_id, ids["inv_b"], 5_000)
    after = receivables_ageing(store, as_of="2026-12-31", party_id=ids["party_id"])
    assert after["61_90"] == 30_000
    assert after["1_30"] == 25_000
    assert after["total"] == 55_000
    # Invoices issued after as_of did not exist yet.
    empty = receivables_ageing(store, as_of="2026-09-01", party_id=ids["party_id"])
    assert empty["total"] == 0
    assert empty["current"] == 0


def test_credit_notes_outstanding_report(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_invoices(store, cregistry)
    note_id = make_credit_note(store, cregistry, "CN-OUT", ids["party_id"], 20_000)
    apply_credit_note(store, cregistry, note_id, ids["inv_a"], 12_000)
    make_credit_note(store, cregistry, "CN-DRAFT", ids["party_id"], 9_000, issue=False)
    full_id = make_credit_note(store, cregistry, "CN-FULL", ids["party_id"], 3_000)
    apply_credit_note(store, cregistry, full_id, ids["inv_b"], 3_000)
    rows = credit_notes_outstanding(store)
    assert len(rows) == 1
    assert rows[0]["party_id"] == ids["party_id"]
    assert rows[0]["credit_notes"] == 1
    assert rows[0]["amount_cents"] == 20_000
    assert rows[0]["applied_cents"] == 12_000
    assert rows[0]["outstanding_cents"] == 8_000


def test_allocate_payment_rolls_back_on_mid_loop_conflict(
    store: Store, cregistry: SpecRegistry
) -> None:
    ids = seed_invoices(store, cregistry)
    # Pre-create the code the second allocation would use, so the
    # first allocation succeeds and the second conflicts.
    create_record(
        store,
        cregistry,
        "payment",
        {
            "code": f"PAY-X-{ids['inv_b']}",
            "party_id": ids["party_id"],
            "amount_cents": 1,
            "received_on": "2026-12-01",
        },
    )
    with pytest.raises(ConflictError):
        allocate_payment(
            store,
            cregistry,
            code_prefix="PAY-X",
            party_id=ids["party_id"],
            amount_cents=65_000,
            received_on="2026-12-20",
        )
    # Nothing from the failed allocation survived: no first payment,
    # first invoice still issued and fully outstanding.
    codes = [row["code"] for row in store.query("SELECT code FROM payments ORDER BY id")]
    assert codes == [f"PAY-X-{ids['inv_b']}"]
    assert get_record(store, cregistry, "invoice", ids["inv_a"])["status"] == "issued"
    assert invoice_outstanding(store, ids["inv_a"]) == 50_000
