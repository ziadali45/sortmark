"""Procurement pricing, conversion, receipts, matching and reports."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.cli_procurement import (
    PROCUREMENT_COMMAND_PERMISSIONS,
    add_procurement_commands,
    parse_deliveries,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.procurement import (
    approval_tier,
    approve_requisition,
    approve_supplier_invoice,
    convert_requisition,
    fill_bp,
    line_value_cents,
    match_decision,
    match_supplier_invoice,
    order_lines,
    order_totals,
    price_order,
    receive_goods,
    received_value_cents,
    requisition_value_cents,
    send_order,
    submit_requisition,
)
from sortmark.procurement_reports import (
    invoice_ageing,
    invoice_exceptions,
    open_orders,
    overdue_deliveries,
    receipt_summary,
    requisition_pipeline,
    supplier_spend,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_procurement_specs import (
    procurement_registry,
    procurement_store,
    seed_base,
    seed_requisition,
    seed_supplier_invoice,
)


@pytest.fixture()
def registry() -> SpecRegistry:
    return procurement_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = procurement_store(tmp_path / "procurement.db")
    yield opened
    opened.close()


def test_line_value_and_order_totals_exact() -> None:
    assert line_value_cents(4, 31250) == 125000
    assert line_value_cents(1, 0) == 0
    totals = order_totals([(4, 31250), (10, 1250)], 2000)
    assert totals.subtotal_cents == 137500
    assert totals.tax_cents == 27500
    assert totals.total_cents == 165000
    assert totals.line_count == 2
    # Tax rounds half-up once on the subtotal: 999 at 2000 bp is
    # 199.8 -> 200, never 199.
    odd = order_totals([(3, 333)], 2000)
    assert (odd.subtotal_cents, odd.tax_cents, odd.total_cents) == (999, 200, 1199)
    assert order_totals([], 2000).total_cents == 0
    with pytest.raises(ValidationError):
        line_value_cents(0, 100)
    with pytest.raises(ValidationError):
        order_totals([(1, 100)], 10001)


def test_approval_tier_boundaries() -> None:
    assert approval_tier(0) == "supervisor"
    assert approval_tier(50_000) == "supervisor"
    assert approval_tier(50_001) == "manager"
    assert approval_tier(250_000) == "manager"
    assert approval_tier(250_001) == "director"
    assert approval_tier(1_000_000) == "director"
    assert approval_tier(1_000_001) == "board"
    with pytest.raises(ValidationError):
        approval_tier(-1)


def test_fill_bp_floors_and_refuses_overfill() -> None:
    assert fill_bp(0, 4) == 0
    assert fill_bp(3, 4) == 7500
    assert fill_bp(1, 3) == 3333
    assert fill_bp(4, 4) == 10000
    with pytest.raises(ValidationError):
        fill_bp(5, 4)
    with pytest.raises(ValidationError):
        fill_bp(0, 0)


def test_match_decision_tolerance_exact() -> None:
    exact = match_decision(invoiced_cents=125000, received_value_cents=125000, tolerance_bp=100)
    assert exact.variance_cents == 0
    assert exact.tolerance_cents == 1250
    assert exact.within_tolerance is True
    edge = match_decision(invoiced_cents=126250, received_value_cents=125000, tolerance_bp=100)
    assert edge.variance_cents == 1250
    assert edge.within_tolerance is True
    over = match_decision(invoiced_cents=126251, received_value_cents=125000, tolerance_bp=100)
    assert over.variance_cents == 1251
    assert over.within_tolerance is False
    under = match_decision(invoiced_cents=120000, received_value_cents=125000, tolerance_bp=100)
    assert under.variance_cents == -5000
    assert under.within_tolerance is False
    nothing = match_decision(invoiced_cents=1, received_value_cents=0, tolerance_bp=10000)
    assert nothing.tolerance_cents == 0
    assert nothing.within_tolerance is False


def seed_priced_requisition(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> dict[str, object]:
    """Requisition with belt and fastener lines worth 137500 cents."""
    requisition = seed_requisition(store, registry, ids)
    create_record(
        store,
        registry,
        "requisition-line",
        {
            "code": "REQ-101-1",
            "requisition_id": row_int(requisition, "id"),
            "description": "Belt section 10m",
            "quantity": 4,
            "unit_cost_cents": 31250,
        },
    )
    create_record(
        store,
        registry,
        "requisition-line",
        {
            "code": "REQ-101-2",
            "requisition_id": row_int(requisition, "id"),
            "description": "Fastener kit",
            "quantity": 10,
            "unit_cost_cents": 1250,
        },
    )
    return requisition


def test_submit_requisition_prices_from_lines(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = seed_priced_requisition(store, registry, ids)
    assert requisition_value_cents(store, registry, row_int(requisition, "id")) == 137500
    submitted = submit_requisition(store, registry, row_int(requisition, "id"))
    assert submitted["status"] == "submitted"
    # The guessed 125000 estimate is replaced by the priced value.
    assert submitted["estimated_cents"] == 137500
    with pytest.raises(ConflictError):
        submit_requisition(store, registry, row_int(requisition, "id"))


def test_submit_empty_requisition_refused(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = seed_requisition(store, registry, ids)
    with pytest.raises(ConflictError, match="no priced lines"):
        submit_requisition(store, registry, row_int(requisition, "id"))
    unchanged = get_record(store, registry, "purchase-requisition", row_int(requisition, "id"))
    assert unchanged["status"] == "draft"
    assert unchanged["estimated_cents"] == 125000


def test_approve_requisition_tier_gate(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = seed_priced_requisition(store, registry, ids)
    requisition_id = row_int(requisition, "id")
    with pytest.raises(ConflictError, match="not submitted"):
        approve_requisition(store, registry, requisition_id, tier="manager")
    submit_requisition(store, registry, requisition_id)
    # 137500 cents needs manager tier; supervisor is refused.
    with pytest.raises(ConflictError, match="needs manager approval"):
        approve_requisition(store, registry, requisition_id, tier="supervisor")
    with pytest.raises(ValidationError, match="tier must be one of"):
        approve_requisition(store, registry, requisition_id, tier="chief")
    approved = approve_requisition(store, registry, requisition_id, tier="director")
    assert approved["status"] == "approved"


def approved_requisition(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> dict[str, object]:
    requisition = seed_priced_requisition(store, registry, ids)
    submit_requisition(store, registry, row_int(requisition, "id"))
    return approve_requisition(store, registry, row_int(requisition, "id"), tier="manager")


def test_convert_requisition_copies_lines_and_prices(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = approved_requisition(store, registry, ids)
    result = convert_requisition(
        store,
        registry,
        row_int(requisition, "id"),
        code="PO-501",
        party_id=ids["party_id"],
        ordered_on="2027-01-12",
        promised_on="2027-01-25",
        tax_bp=2000,
    )
    order = result["order"]
    assert isinstance(order, dict)
    assert order["status"] == "draft"
    assert order["subtotal_cents"] == 137500
    assert order["tax_cents"] == 27500
    assert order["total_cents"] == 165000
    assert order["requisition_id"] == row_int(requisition, "id")
    lines = result["lines"]
    assert isinstance(lines, list)
    assert [line["code"] for line in lines] == ["PO-501-1", "PO-501-2"]
    assert [line["quantity_ordered"] for line in lines] == [4, 10]
    converted = get_record(store, registry, "purchase-requisition", row_int(requisition, "id"))
    assert converted["status"] == "converted"
    sent = send_order(store, registry, row_int(order, "id"))
    assert sent["status"] == "sent"
    with pytest.raises(ConflictError, match="not approved"):
        convert_requisition(
            store,
            registry,
            row_int(requisition, "id"),
            code="PO-502",
            party_id=ids["party_id"],
            ordered_on="2027-01-12",
            promised_on="2027-01-25",
        )
    assert len(list_records(store, registry, "purchase-order")) == 1


def sent_order(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    """Converted, sent PO-501: 4 belts and 10 fastener kits."""
    requisition = approved_requisition(store, registry, ids)
    result = convert_requisition(
        store,
        registry,
        row_int(requisition, "id"),
        code="PO-501",
        party_id=ids["party_id"],
        ordered_on="2027-01-12",
        promised_on="2027-01-25",
        tax_bp=2000,
    )
    order = result["order"]
    assert isinstance(order, dict)
    return send_order(store, registry, row_int(order, "id"))


def test_receive_goods_partial_then_full(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = sent_order(store, registry, ids)
    lines = order_lines(store, registry, row_int(order, "id"))
    belt_line, kit_line = row_int(lines[0], "id"), row_int(lines[1], "id")
    first = receive_goods(
        store,
        registry,
        row_int(order, "id"),
        code="GRN-1",
        received_on="2027-01-24",
        receiver="Gate keeper",
        deliveries=[(belt_line, 3, 1), (kit_line, 10, 0)],
    )
    receipt = first["receipt"]
    assert isinstance(receipt, dict)
    assert receipt["status"] == "posted"
    assert receipt["quantity_received"] == 13
    assert receipt["quantity_rejected"] == 1
    # 3 x 31250 + 10 x 1250 = 106250 cents received.
    assert receipt["received_value_cents"] == 106250
    assert first["fill_bp"] == 9285  # 13 of 14 units floors to 9285 bp
    partial = first["order"]
    assert isinstance(partial, dict)
    assert partial["status"] == "partially_received"
    assert received_value_cents(store, registry, row_int(order, "id")) == 106250
    second = receive_goods(
        store,
        registry,
        row_int(order, "id"),
        code="GRN-2",
        received_on="2027-01-27",
        receiver="Gate keeper",
        deliveries=[(belt_line, 1, 0)],
    )
    assert second["fill_bp"] == 10000
    full = second["order"]
    assert isinstance(full, dict)
    assert full["status"] == "received"
    assert received_value_cents(store, registry, row_int(order, "id")) == 137500


def test_receive_goods_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = sent_order(store, registry, ids)
    lines = order_lines(store, registry, row_int(order, "id"))
    belt_line = row_int(lines[0], "id")
    with pytest.raises(ConflictError, match="over-delivers"):
        receive_goods(
            store,
            registry,
            row_int(order, "id"),
            code="GRN-X",
            received_on="2027-01-24",
            receiver="Gate keeper",
            deliveries=[(belt_line, 5, 0)],
        )
    with pytest.raises(ValidationError, match="appears twice"):
        receive_goods(
            store,
            registry,
            row_int(order, "id"),
            code="GRN-X",
            received_on="2027-01-24",
            receiver="Gate keeper",
            deliveries=[(belt_line, 1, 0), (belt_line, 1, 0)],
        )
    with pytest.raises(ValidationError, match="not on order"):
        receive_goods(
            store,
            registry,
            row_int(order, "id"),
            code="GRN-X",
            received_on="2027-01-24",
            receiver="Gate keeper",
            deliveries=[(9999, 1, 0)],
        )
    assert list_records(store, registry, "goods-receipt") == []
    unchanged = get_record(store, registry, "purchase-order", row_int(order, "id"))
    assert unchanged["status"] == "sent"
    assert order_lines(store, registry, row_int(order, "id"))[0]["quantity_received"] == 0


def test_price_and_send_order_gates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = create_record(
        store,
        registry,
        "purchase-order",
        {
            "code": "PO-900",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "ordered_on": "2027-01-12",
            "promised_on": "2027-01-25",
            "tax_bp": 2000,
        },
    )
    with pytest.raises(ConflictError, match="no priced lines"):
        send_order(store, registry, row_int(order, "id"))
    create_record(
        store,
        registry,
        "purchase-order-line",
        {
            "code": "PO-900-1",
            "order_id": row_int(order, "id"),
            "description": "Motor",
            "quantity_ordered": 2,
            "unit_cost_cents": 50000,
        },
    )
    priced = price_order(store, registry, row_int(order, "id"))
    assert priced["subtotal_cents"] == 100000
    assert priced["tax_cents"] == 20000
    assert priced["total_cents"] == 120000
    sent = send_order(store, registry, row_int(order, "id"))
    assert sent["status"] == "sent"
    with pytest.raises(ConflictError, match="not draft"):
        price_order(store, registry, row_int(order, "id"))


def fully_received_order(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> dict[str, object]:
    order = sent_order(store, registry, ids)
    lines = order_lines(store, registry, row_int(order, "id"))
    receive_goods(
        store,
        registry,
        row_int(order, "id"),
        code="GRN-1",
        received_on="2027-01-24",
        receiver="Gate keeper",
        deliveries=[(row_int(lines[0], "id"), 4, 0), (row_int(lines[1], "id"), 10, 0)],
    )
    return get_record(store, registry, "purchase-order", row_int(order, "id"))


def test_match_supplier_invoice_within_tolerance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = fully_received_order(store, registry, ids)
    # Invoice gross 165000 incl 27500 tax: net 137500 = received.
    invoice = create_record(
        store,
        registry,
        "supplier-invoice",
        {
            "code": "SINV-1",
            "party_id": ids["party_id"],
            "order_id": row_int(order, "id"),
            "invoice_ref": "BW-778",
            "issued_on": "2027-01-26",
            "due_on": "2027-02-25",
            "amount_cents": 165000,
            "tax_cents": 27500,
        },
    )
    result = match_supplier_invoice(
        store, registry, row_int(invoice, "id"), code="MATCH-1", matched_on="2027-01-27"
    )
    match = result["match"]
    assert isinstance(match, dict)
    assert match["status"] == "matched"
    assert match["invoiced_cents"] == 137500
    assert match["received_value_cents"] == 137500
    assert match["variance_cents"] == 0
    matched_invoice = result["invoice"]
    assert isinstance(matched_invoice, dict)
    assert matched_invoice["status"] == "matched"
    assert matched_invoice["matched_cents"] == 137500
    approved = approve_supplier_invoice(store, registry, row_int(invoice, "id"))
    assert approved["status"] == "approved"
    with pytest.raises(ConflictError, match="not matchable"):
        match_supplier_invoice(
            store, registry, row_int(invoice, "id"), code="MATCH-2", matched_on="2027-01-28"
        )


def test_match_supplier_invoice_exception_disputes(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = fully_received_order(store, registry, ids)
    # Seeded invoice net is 125000 against 137500 received: the
    # -12500 variance is far outside 100 bp tolerance (1375).
    invoice = seed_supplier_invoice(store, registry, ids, row_int(order, "id"))
    result = match_supplier_invoice(
        store, registry, row_int(invoice, "id"), code="MATCH-1", matched_on="2027-01-27"
    )
    match = result["match"]
    assert isinstance(match, dict)
    assert match["status"] == "exception"
    assert match["variance_cents"] == -12500
    disputed = result["invoice"]
    assert isinstance(disputed, dict)
    assert disputed["status"] == "disputed"
    assert disputed["matched_cents"] == 0
    with pytest.raises(ConflictError, match="not matched"):
        approve_supplier_invoice(store, registry, row_int(invoice, "id"))
    exceptions = invoice_exceptions(store, registry)
    assert [(row["code"], row["variance_cents"]) for row in exceptions] == [("MATCH-1", -12500)]


def test_procurement_command_permissions() -> None:
    assert PROCUREMENT_COMMAND_PERMISSIONS == {
        "submit-requisition": "procurement.write",
        "approve-requisition": "procurement.write",
        "convert-requisition": "procurement.write",
        "price-order": "procurement.write",
        "send-order": "procurement.write",
        "receive-goods": "procurement.write",
        "match-supplier-invoice": "procurement.write",
        "approve-supplier-invoice": "procurement.write",
        "procurement-report": "report.view",
    }
    assert parse_deliveries("3:4:1, 5:10:0") == [(3, 4, 1), (5, 10, 0)]
    with pytest.raises(ValidationError, match="line-id:received:rejected"):
        parse_deliveries("3:4")
    with pytest.raises(ValidationError, match="whole numbers"):
        parse_deliveries("3:many:0")


def test_procurement_reports_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = sent_order(store, registry, ids)
    lines = order_lines(store, registry, row_int(order, "id"))
    receive_goods(
        store,
        registry,
        row_int(order, "id"),
        code="GRN-1",
        received_on="2027-01-24",
        receiver="Gate keeper",
        deliveries=[(row_int(lines[0], "id"), 3, 1)],
    )
    invoice = seed_supplier_invoice(store, registry, ids, row_int(order, "id"))
    assert open_orders(store, registry) == [
        {
            "order_id": row_int(order, "id"),
            "code": "PO-501",
            "party_id": ids["party_id"],
            "promised_on": "2027-01-25",
            "status": "partially_received",
            "quantity_ordered": 14,
            "quantity_received": 3,
            "fill_bp": 2142,
            "total_cents": 165000,
        }
    ]
    assert [row["code"] for row in overdue_deliveries(store, registry, on_date="2027-01-26")] == [
        "PO-501"
    ]
    assert overdue_deliveries(store, registry, on_date="2027-01-25") == []
    assert requisition_pipeline(store, registry) == [
        {"status": "converted", "requisitions": 1, "estimated_cents": 137500}
    ]
    spend = supplier_spend(store, registry)
    assert spend == [
        {
            "party_id": ids["party_id"],
            "orders": 1,
            "ordered_cents": 165000,
            "invoices": 1,
            "invoiced_cents": 150000,
            "invoiced_bp": 9090,
        }
    ]
    assert receipt_summary(store, registry) == [
        {
            "order_id": row_int(order, "id"),
            "receipts": 1,
            "quantity_received": 3,
            "quantity_rejected": 1,
            "received_value_cents": 93750,
            "rejection_bp": 2500,
        }
    ]
    # Invoice due 2027-02-25 is 35 days past due on 2027-04-01.
    ageing = invoice_ageing(store, registry, as_of="2027-04-01")
    assert ageing == [
        {"bucket": "current", "invoices": 0, "amount_cents": 0},
        {"bucket": "1_30", "invoices": 0, "amount_cents": 0},
        {"bucket": "31_60", "invoices": 1, "amount_cents": 150000},
        {"bucket": "61_90", "invoices": 0, "amount_cents": 0},
        {"bucket": "over_90", "invoices": 0, "amount_cents": 0},
    ]
    assert row_int(invoice, "id") > 0


def test_procurement_cli_handlers(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = seed_priced_requisition(store, registry, ids)
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_procurement_commands(subparsers)
    submit_args = parser.parse_args(
        ["submit-requisition", "--requisition-id", str(requisition["id"])]
    )
    submit_args.actor = "cli"
    submitted = submit_args.handler(store, registry, submit_args)
    assert submitted["status"] == "submitted"
    report_args = parser.parse_args(["procurement-report", "--on", "2027-01-20"])
    report_args.actor = "cli"
    report = report_args.handler(store, registry, report_args)
    assert sorted(report) == [
        "invoice_ageing",
        "invoice_exceptions",
        "open_orders",
        "overdue_deliveries",
        "receipt_summary",
        "requisition_pipeline",
        "supplier_spend",
    ]
    assert report["requisition_pipeline"] == [
        {"status": "submitted", "requisitions": 1, "estimated_cents": 137500}
    ]
