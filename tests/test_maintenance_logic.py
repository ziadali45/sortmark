"""Maintenance logic: exact pure rules and transactional operations."""

import json
from pathlib import Path

import pytest

from sortmark.cli import main, permission_for_command
from sortmark.downtime import (
    availability_bp,
    downtime_end_minute,
    downtime_share_bp,
    mtbf_minutes,
    mttr_minutes,
    record_downtime,
    verify_downtime,
)
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.maintenance import (
    cancel_work_order,
    complete_schedule,
    complete_work_order,
    cost_variance_bp,
    due_on_for_priority,
    escalate_overdue_work_orders,
    escalated_priority,
    generate_due_work_orders,
    hold_work_order,
    labour_cost_cents,
    next_due_on,
    open_work_order,
    overdue_schedules,
    priority_at_rank,
    priority_rank,
    resume_work_order,
    schedule_due,
    start_work_order,
    work_order_cost,
    work_order_days_overdue,
)
from sortmark.maintenance_reports import (
    availability_by_equipment,
    downtime_by_cause,
    downtime_by_kind,
    labour_parts_split,
    low_stock_report,
    maintenance_summary,
    mttr_by_equipment,
    overdue_work_orders,
    schedule_compliance,
    spare_consumption_by_part,
    spare_movements_by_kind,
    spare_value_by_category,
    work_order_cost_by_equipment,
    work_order_cost_by_month,
    work_orders_by_priority,
    work_orders_by_status,
)
from sortmark.records import create_record, get_record
from sortmark.spares import (
    adjust_spare_stock,
    issue_spare,
    parts_line_cost_cents,
    receive_spare,
    reorder_needed,
    return_spare,
    stock_value_cents,
    suggested_reorder_qty,
    weighted_average_cost_cents,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transfer import export_data, import_data
from sortmark.transitions import transition_record


def seed_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    equipment_values = {
        "code": "BALER1",
        "facility_id": facility["id"],
        "name": "Main baler",
        "kind": "baler",
        "installed_on": "2024-03-01",
    }
    equipment = create_record(store, registry, "equipment", equipment_values)
    user_values = {
        "code": "ADA",
        "name": "Ada Fitter",
        "email": "ada@example.com",
        "facility_id": facility["id"],
    }
    user = create_record(store, registry, "user", user_values)
    user = transition_record(store, registry, "user", int(str(user["id"])), "active")
    supplier = create_record(
        store, registry, "party", {"code": "PARTSCO", "name": "Parts Co", "kind": "supplier"}
    )
    return {
        "facility_id": int(str(facility["id"])),
        "equipment_id": int(str(equipment["id"])),
        "user_id": int(str(user["id"])),
        "supplier_id": int(str(supplier["id"])),
    }


def test_priority_ranks_and_sla_due_dates() -> None:
    assert [priority_rank(p) for p in ("low", "normal", "high", "urgent", "critical")] == [
        0,
        1,
        2,
        3,
        4,
    ]
    assert priority_at_rank(-3) == "low"
    assert priority_at_rank(99) == "critical"
    assert due_on_for_priority("critical", "2026-12-25") == "2026-12-25"
    assert due_on_for_priority("urgent", "2026-12-25") == "2026-12-26"
    assert due_on_for_priority("high", "2026-12-25") == "2026-12-28"
    assert due_on_for_priority("normal", "2026-12-25") == "2027-01-01"
    assert due_on_for_priority("low", "2026-12-25") == "2027-01-24"
    with pytest.raises(ValidationError, match="priority must be one of"):
        priority_rank("whenever")
    with pytest.raises(ValidationError, match="rank must be an integer"):
        priority_at_rank(True)


def test_escalation_steps_and_idempotence() -> None:
    assert work_order_days_overdue("2026-12-28", "2026-12-25") == -3
    assert work_order_days_overdue("", "2026-12-25") == 0
    assert escalated_priority("normal", "2026-12-28", "2026-12-28") == "normal"
    assert escalated_priority("normal", "2026-12-28", "2026-12-29") == "high"
    assert escalated_priority("normal", "2026-12-28", "2027-01-01") == "urgent"
    assert escalated_priority("normal", "2026-12-28", "2027-01-05") == "critical"
    assert escalated_priority("low", "2026-12-01", "2027-02-01") == "critical"
    assert escalated_priority("critical", "2026-12-01", "2027-02-01") == "critical"
    once = escalated_priority("normal", "2026-12-28", "2027-01-01")
    assert escalated_priority(once, "2026-12-28", "2027-01-01") == once
    assert escalated_priority("low", "2026-12-28", "2026-12-29") == "high"
    assert escalated_priority("urgent", "2026-12-28", "2026-12-29") == "urgent"


def test_labour_and_parts_costing_exact_cents() -> None:
    assert labour_cost_cents(90, 6000) == 9000
    assert labour_cost_cents(25, 5000) == 2083
    assert labour_cost_cents(1, 3000) == 50
    assert labour_cost_cents(0, 6000) == 0
    assert parts_line_cost_cents(3, 1850) == 5550
    cost = work_order_cost(90, 6000, 5550)
    assert cost.labour_cents == 9000
    assert cost.parts_cents == 5550
    assert cost.total_cents == 14550
    assert cost_variance_bp(120, 90) == 7500
    assert cost_variance_bp(120, 150) == 12500
    assert cost_variance_bp(0, 90) == 0
    with pytest.raises(ValidationError, match="labour_minutes"):
        labour_cost_cents(-1, 6000)
    with pytest.raises(ValidationError, match="parts_cents"):
        work_order_cost(10, 6000, -5)


def test_schedule_due_states_and_escalation() -> None:
    assert next_due_on("2026-12-25", 90) == "2027-03-25"
    scheduled = schedule_due("2027-01-20", 7, "2026-12-25", 90)
    assert (scheduled.state, scheduled.days_until_due, scheduled.escalation) == (
        "scheduled",
        26,
        "normal",
    )
    soon = schedule_due("2027-01-01", 7, "2026-12-25", 90)
    assert (soon.state, soon.days_until_due) == ("due_soon", 7)
    due = schedule_due("2026-12-25", 7, "2026-12-25", 90)
    assert (due.state, due.escalation) == ("due", "high")
    mild = schedule_due("2026-12-20", 7, "2026-12-25", 90)
    assert (mild.state, mild.days_until_due, mild.escalation) == ("overdue", -5, "high")
    urgent = schedule_due("2026-11-25", 7, "2026-12-25", 90)
    assert urgent.escalation == "urgent"
    critical = schedule_due("2026-11-01", 7, "2026-12-25", 90)
    assert critical.escalation == "critical"
    with pytest.raises(ValidationError, match="interval_days"):
        next_due_on("2026-12-25", 0)
    with pytest.raises(ValidationError, match="interval_days"):
        schedule_due("2027-01-01", 7, "2026-12-25", 0)


def test_reorder_and_stock_value_rules() -> None:
    assert reorder_needed(2, 2) is True
    assert reorder_needed(3, 2) is False
    assert reorder_needed(0, 0) is False
    assert suggested_reorder_qty(2, 2, 6) == 6
    assert suggested_reorder_qty(1, 4, 0) == 7
    assert suggested_reorder_qty(9, 4, 6) == 0
    assert stock_value_cents(7, 1850) == 12950
    assert weighted_average_cost_cents(4, 1000, 6, 2000) == 1600
    assert weighted_average_cost_cents(0, 0, 5, 1234) == 1234
    assert weighted_average_cost_cents(3, 1000, 1, 1001) == 1000
    with pytest.raises(ValidationError, match="received_qty"):
        weighted_average_cost_cents(1, 100, 0, 100)


def test_availability_and_reliability_exact() -> None:
    assert availability_bp(960, 96) == 9000
    assert availability_bp(960, 0) == 10000
    assert availability_bp(960, 960) == 0
    assert availability_bp(0, 0) == 0
    assert availability_bp(700, 1) == 9985
    assert downtime_share_bp(960, 96) == 1000
    assert downtime_share_bp(0, 0) == 0
    assert mttr_minutes(190, 2) == 95
    assert mttr_minutes(100, 3) == 33
    assert mttr_minutes(100, 0) == 0
    assert mtbf_minutes(10000, 4) == 2500
    assert mtbf_minutes(10000, 0) == 0
    assert downtime_end_minute(600, 95) == 695
    assert downtime_end_minute(1400, 80) == 40
    with pytest.raises(ValidationError, match="cannot exceed planned"):
        availability_bp(60, 61)
    with pytest.raises(ValidationError, match="start_minute"):
        downtime_end_minute(1440, 10)


def test_open_start_hold_complete_work_order(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-1",
            "equipment_id": ids["equipment_id"],
            "title": "Replace ram seal",
            "priority": "high",
            "assigned_user_id": ids["user_id"],
            "opened_on": "2026-12-25",
            "estimated_minutes": 120,
        },
        actor="fitter",
    )
    assert order["due_on"] == "2026-12-28"
    assert order["status"] == "open"
    order_id = int(str(order["id"]))
    with pytest.raises(TransitionError):
        complete_work_order(store, registry, order_id, closed_on="2026-12-26", labour_minutes=90)
    untouched = get_record(store, registry, "work-order", order_id)
    assert untouched["status"] == "open"
    assert untouched["labour_minutes"] == 0
    assert untouched["closed_on"] == ""
    started = start_work_order(store, registry, order_id, actor="fitter")
    assert started["status"] == "in_progress"
    equipment = get_record(store, registry, "equipment", ids["equipment_id"])
    assert equipment["status"] == "maintenance"
    assert hold_work_order(store, registry, order_id)["status"] == "on_hold"
    assert resume_work_order(store, registry, order_id)["status"] == "in_progress"
    done = complete_work_order(
        store,
        registry,
        order_id,
        closed_on="2026-12-26",
        labour_minutes=90,
        labour_rate_cents_per_hour=6000,
        downtime_minutes=95,
        actor="fitter",
    )
    assert done["status"] == "done"
    assert done["labour_cost_cents"] == 9000
    assert done["parts_cost_cents"] == 0
    assert done["total_cost_cents"] == 9000
    assert done["downtime_minutes"] == 95
    equipment = get_record(store, registry, "equipment", ids["equipment_id"])
    assert equipment["status"] == "operational"
    audits = store.query("SELECT action, actor FROM audit_log WHERE entity = 'work-order'")
    actions = [row["action"] for row in audits]
    assert actions == ["create", "transition", "transition", "transition", "update", "transition"]
    assert audits[0]["actor"] == "fitter"


def test_open_work_order_guards_and_cancel(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    transition_record(store, registry, "user", ids["user_id"], "suspended")
    with pytest.raises(ConflictError, match="cannot take work"):
        open_work_order(
            store,
            registry,
            {
                "code": "WO-BAD",
                "equipment_id": ids["equipment_id"],
                "title": "No fitter",
                "assigned_user_id": ids["user_id"],
                "opened_on": "2026-12-25",
            },
        )
    transition_record(store, registry, "equipment", ids["equipment_id"], "out_of_service")
    with pytest.raises(ConflictError, match="out_of_service"):
        open_work_order(
            store,
            registry,
            {
                "code": "WO-PM",
                "equipment_id": ids["equipment_id"],
                "title": "Preventive on dead kit",
                "kind": "preventive",
                "opened_on": "2026-12-25",
            },
        )
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-FIX",
            "equipment_id": ids["equipment_id"],
            "title": "Repair drive",
            "kind": "breakdown",
            "priority": "critical",
            "opened_on": "2026-12-25",
            "due_on": "2026-12-27",
        },
    )
    assert order["due_on"] == "2026-12-27"
    cancelled = cancel_work_order(store, registry, int(str(order["id"])), closed_on="2026-12-26")
    assert cancelled["status"] == "cancelled"
    assert cancelled["closed_on"] == "2026-12-26"
    with pytest.raises(ValidationError, match="closed_on is before opened_on"):
        cancel_work_order(store, registry, int(str(order["id"])), closed_on="2026-12-20")


def make_schedule(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str, next_due: str
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "maintenance-schedule",
        {
            "code": code,
            "equipment_id": ids["equipment_id"],
            "title": f"Service {code}",
            "interval_days": 30,
            "lead_days": 7,
            "next_due_on": next_due,
            "estimated_minutes": 60,
            "assigned_user_id": ids["user_id"],
        },
    )


def test_generate_due_work_orders_and_complete_advances_schedule(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    overdue = make_schedule(store, registry, ids, "PM-OLD", "2026-12-10")
    make_schedule(store, registry, ids, "PM-SOON", "2027-01-01")
    make_schedule(store, registry, ids, "PM-LATER", "2027-03-01")
    paused = make_schedule(store, registry, ids, "PM-PAUSED", "2026-12-01")
    transition_record(store, registry, "maintenance-schedule", int(str(paused["id"])), "paused")
    created = generate_due_work_orders(
        store, registry, on_date="2026-12-25", code_prefix="PM", actor="planner"
    )
    assert [row["code"] for row in created] == ["PM-PM-OLD", "PM-PM-SOON"]
    assert created[0]["priority"] == "critical"
    assert created[0]["kind"] == "preventive"
    assert created[0]["due_on"] == "2026-12-10"
    assert created[0]["assigned_user_id"] == ids["user_id"]
    assert created[1]["priority"] == "normal"
    again = generate_due_work_orders(store, registry, on_date="2026-12-25", code_prefix="PM")
    assert again == []
    listed = overdue_schedules(store, "2026-12-25")
    assert [row["code"] for row in listed] == ["PM-OLD"]
    assert listed[0]["days_overdue"] == 15
    assert listed[0]["escalation"] == "critical"
    assert listed[0]["equipment_code"] == "BALER1"
    order_id = int(str(created[0]["id"]))
    start_work_order(store, registry, order_id)
    complete_work_order(
        store,
        registry,
        order_id,
        closed_on="2026-12-26",
        labour_minutes=60,
        labour_rate_cents_per_hour=6000,
    )
    schedule = get_record(store, registry, "maintenance-schedule", int(str(overdue["id"])))
    assert schedule["last_done_on"] == "2026-12-26"
    assert schedule["next_due_on"] == "2027-01-25"
    equipment = get_record(store, registry, "equipment", ids["equipment_id"])
    assert equipment["last_service_on"] == "2026-12-26"
    assert equipment["status"] == "operational"


def test_complete_schedule_and_escalate_overdue(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    schedule = make_schedule(store, registry, ids, "PM-1", "2027-01-10")
    advanced = complete_schedule(store, registry, int(str(schedule["id"])), done_on="2026-12-25")
    assert advanced["last_done_on"] == "2026-12-25"
    assert advanced["next_due_on"] == "2027-01-24"
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-LATE",
            "equipment_id": ids["equipment_id"],
            "title": "Late job",
            "priority": "normal",
            "opened_on": "2026-12-01",
            "due_on": "2026-12-08",
        },
    )
    fresh = open_work_order(
        store,
        registry,
        {
            "code": "WO-FRESH",
            "equipment_id": ids["equipment_id"],
            "title": "Fresh job",
            "priority": "low",
            "opened_on": "2026-12-24",
        },
    )
    raised = escalate_overdue_work_orders(store, registry, on_date="2026-12-25", actor="planner")
    assert raised == [
        {
            "id": order["id"],
            "code": "WO-LATE",
            "from_priority": "normal",
            "to_priority": "critical",
            "days_overdue": 17,
        }
    ]
    assert escalate_overdue_work_orders(store, registry, on_date="2026-12-25") == []
    unchanged = get_record(store, registry, "work-order", int(str(fresh["id"])))
    assert unchanged["priority"] == "low"
    transition_record(store, registry, "maintenance-schedule", int(str(schedule["id"])), "retired")
    with pytest.raises(ConflictError, match="retired"):
        complete_schedule(store, registry, int(str(schedule["id"])), done_on="2026-12-26")
    with pytest.raises(ValidationError, match="code_prefix"):
        generate_due_work_orders(store, registry, on_date="2026-12-25", code_prefix="")


def make_spare(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "spare-part",
        {
            "code": "BRG-6205",
            "facility_id": ids["facility_id"],
            "name": "Bearing 6205",
            "category": "bearing",
            "stock_qty": 4,
            "reorder_point": 2,
            "reorder_qty": 6,
            "unit_cost_cents": 1000,
            "supplier_id": ids["supplier_id"],
        },
    )


def test_receive_spare_blends_cost_and_rolls_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare = make_spare(store, registry, ids)
    spare_id = int(str(spare["id"]))
    result = receive_spare(
        store,
        registry,
        code="RCV-1",
        spare_part_id=spare_id,
        qty=6,
        unit_cost_cents=2000,
        occurred_on="2026-12-25",
        reference="PO-9",
        actor="stores",
    )
    assert result["stock_qty"] == 10
    part = get_record(store, registry, "spare-part", spare_id)
    assert part["stock_qty"] == 10
    assert part["unit_cost_cents"] == 1600
    movement = result["movement"]
    assert isinstance(movement, dict)
    assert movement["kind"] == "receipt"
    assert movement["qty_delta"] == 6
    assert movement["balance_after"] == 10
    assert movement["value_cents"] == 12000
    with pytest.raises(ConflictError, match="conflicts"):
        receive_spare(
            store,
            registry,
            code="RCV-1",
            spare_part_id=spare_id,
            qty=5,
            unit_cost_cents=3000,
            occurred_on="2026-12-26",
        )
    part = get_record(store, registry, "spare-part", spare_id)
    assert part["stock_qty"] == 10
    assert part["unit_cost_cents"] == 1600
    movements = store.query("SELECT code FROM spare_movements ORDER BY id")
    assert [row["code"] for row in movements] == ["RCV-1"]
    with pytest.raises(ValidationError, match="qty must be a positive"):
        receive_spare(
            store,
            registry,
            code="RCV-2",
            spare_part_id=spare_id,
            qty=0,
            unit_cost_cents=100,
            occurred_on="2026-12-26",
        )


def test_issue_spare_updates_stock_cost_and_ledger(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare = make_spare(store, registry, ids)
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-1",
            "equipment_id": ids["equipment_id"],
            "title": "Bearing swap",
            "opened_on": "2026-12-25",
        },
    )
    result = issue_spare(
        store,
        registry,
        code="WOP-1",
        work_order_id=int(str(order["id"])),
        spare_part_id=int(str(spare["id"])),
        qty=3,
        issued_on="2026-12-25",
        actor="stores",
    )
    assert result["stock_qty"] == 1
    assert result["parts_cost_cents"] == 3000
    assert result["total_cost_cents"] == 3000
    assert result["reorder_needed"] is True
    part = get_record(store, registry, "spare-part", int(str(spare["id"])))
    assert part["stock_qty"] == 1
    updated = get_record(store, registry, "work-order", int(str(order["id"])))
    assert updated["parts_cost_cents"] == 3000
    movements = store.query("SELECT code, kind, qty_delta, balance_after FROM spare_movements")
    assert movements == [
        {"code": "WOP-1-MOV", "kind": "issue", "qty_delta": -3, "balance_after": 1}
    ]
    with pytest.raises(ConflictError, match="has 1 in stock, need 2"):
        issue_spare(
            store,
            registry,
            code="WOP-2",
            work_order_id=int(str(order["id"])),
            spare_part_id=int(str(spare["id"])),
            qty=2,
            issued_on="2026-12-25",
        )
    transition_record(store, registry, "spare-part", int(str(spare["id"])), "quarantined")
    with pytest.raises(ConflictError, match="quarantined"):
        issue_spare(
            store,
            registry,
            code="WOP-3",
            work_order_id=int(str(order["id"])),
            spare_part_id=int(str(spare["id"])),
            qty=1,
            issued_on="2026-12-25",
        )


def test_return_spare_partial_then_full(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare = make_spare(store, registry, ids)
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-1",
            "equipment_id": ids["equipment_id"],
            "title": "Bearing swap",
            "opened_on": "2026-12-25",
        },
    )
    issued = issue_spare(
        store,
        registry,
        code="WOP-1",
        work_order_id=int(str(order["id"])),
        spare_part_id=int(str(spare["id"])),
        qty=3,
        issued_on="2026-12-25",
    )
    line = issued["line"]
    assert isinstance(line, dict)
    line_id = int(str(line["id"]))
    partial = return_spare(store, registry, line_id, code="RET-1", qty=1, returned_on="2026-12-26")
    assert partial["status"] == "partially_returned"
    assert partial["stock_qty"] == 2
    assert partial["parts_cost_cents"] == 2000
    full = return_spare(store, registry, line_id, code="RET-2", qty=2, returned_on="2026-12-26")
    assert full["status"] == "returned"
    assert full["stock_qty"] == 4
    assert full["parts_cost_cents"] == 0
    stored_line = get_record(store, registry, "work-order-part", line_id)
    assert (stored_line["returned_qty"], stored_line["line_cost_cents"]) == (3, 0)
    with pytest.raises(ConflictError, match="cannot return"):
        return_spare(store, registry, line_id, code="RET-3", qty=1, returned_on="2026-12-26")
    kinds = store.query("SELECT kind, qty_delta FROM spare_movements ORDER BY id")
    assert [(r["kind"], r["qty_delta"]) for r in kinds] == [
        ("issue", -3),
        ("return", 1),
        ("return", 2),
    ]


def test_adjust_and_write_off_spare_stock(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare_id = int(str(make_spare(store, registry, ids)["id"]))

    def adjust(code: str, delta: int, kind: str = "adjustment") -> dict[str, object]:
        return adjust_spare_stock(
            store,
            registry,
            code=code,
            spare_part_id=spare_id,
            qty_delta=delta,
            occurred_on="2026-12-25",
            kind=kind,
            reference="stocktake",
        )

    assert adjust("ADJ-1", -1)["stock_qty"] == 3
    assert adjust("ADJ-2", -3, "write_off")["stock_qty"] == 0
    with pytest.raises(ConflictError, match="would go negative"):
        adjust("ADJ-3", -1)
    with pytest.raises(ValidationError, match="write_off qty_delta"):
        adjust("ADJ-4", 1, "write_off")
    with pytest.raises(ValidationError, match="non-zero"):
        adjust("ADJ-5", 0)
    with pytest.raises(ValidationError, match="kind must be"):
        adjust("ADJ-6", 1, "receipt")


def test_record_and_verify_downtime(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-1",
            "equipment_id": ids["equipment_id"],
            "title": "Drive fault",
            "kind": "breakdown",
            "opened_on": "2026-12-25",
        },
    )
    event = record_downtime(
        store,
        registry,
        {
            "code": "DT-1",
            "equipment_id": ids["equipment_id"],
            "work_order_id": order["id"],
            "kind": "breakdown",
            "cause": "mechanical",
            "occurred_on": "2026-12-25",
            "start_minute": 600,
            "duration_minutes": 96,
            "planned_minutes": 960,
            "lost_kg": 4200,
        },
        actor="ops",
    )
    assert (event["status"], event["end_minute"], event["availability_bp"]) == (
        "recorded",
        696,
        9000,
    )
    updated = get_record(store, registry, "work-order", int(str(order["id"])))
    assert updated["downtime_minutes"] == 96
    assert verify_downtime(store, registry, int(str(event["id"])))["status"] == "verified"
    with pytest.raises(ValidationError, match="cannot exceed planned"):
        record_downtime(
            store,
            registry,
            {
                "code": "DT-BAD",
                "equipment_id": ids["equipment_id"],
                "occurred_on": "2026-12-25",
                "start_minute": 0,
                "duration_minutes": 61,
                "planned_minutes": 60,
            },
        )


def test_maintenance_reports_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    spare = make_spare(store, registry, ids)
    order = open_work_order(
        store,
        registry,
        {
            "code": "WO-1",
            "equipment_id": ids["equipment_id"],
            "title": "Bearing swap",
            "kind": "breakdown",
            "priority": "urgent",
            "opened_on": "2026-12-20",
        },
    )
    start_work_order(store, registry, int(str(order["id"])))
    issue_spare(
        store,
        registry,
        code="WOP-1",
        work_order_id=int(str(order["id"])),
        spare_part_id=int(str(spare["id"])),
        qty=3,
        issued_on="2026-12-20",
    )
    record_downtime(
        store,
        registry,
        {
            "code": "DT-1",
            "equipment_id": ids["equipment_id"],
            "work_order_id": order["id"],
            "kind": "breakdown",
            "cause": "mechanical",
            "occurred_on": "2026-12-20",
            "start_minute": 600,
            "duration_minutes": 96,
            "planned_minutes": 960,
            "lost_kg": 4200,
        },
    )
    complete_work_order(
        store,
        registry,
        int(str(order["id"])),
        closed_on="2026-12-21",
        labour_minutes=90,
        labour_rate_cents_per_hour=6000,
    )
    late = open_work_order(
        store,
        registry,
        {
            "code": "WO-LATE",
            "equipment_id": ids["equipment_id"],
            "title": "Late job",
            "priority": "high",
            "opened_on": "2026-12-01",
            "due_on": "2026-12-04",
        },
    )
    assert late["status"] == "open"
    make_schedule(store, registry, ids, "PM-OLD", "2026-12-10")
    make_schedule(store, registry, ids, "PM-OK", "2027-02-01")
    by_status = {row["status"]: row for row in work_orders_by_status(store)}
    assert by_status["done"]["total_cents"] == 12000
    assert by_status["done"]["labour_cents"] == 9000
    assert by_status["done"]["parts_cents"] == 3000
    assert by_status["open"]["work_orders"] == 1
    assert work_orders_by_priority(store) == [
        {"priority": "high", "work_orders": 1, "in_progress": 0, "on_hold": 0}
    ]
    overdue = overdue_work_orders(store, "2026-12-25")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [("WO-LATE", 21)]
    cost = work_order_cost_by_equipment(store)
    assert cost[0]["equipment_code"] == "BALER1"
    assert cost[0]["total_cents"] == 12000
    assert cost[0]["avg_total_cents"] == 12000
    assert cost[0]["downtime_minutes"] == 96
    by_month = work_order_cost_by_month(store, "2026-12")
    assert [(row["month"], row["kind"], row["total_cents"]) for row in by_month] == [
        ("2026-12", "breakdown", 12000)
    ]
    split = labour_parts_split(store)
    assert (split["labour_bp"], split["parts_bp"], split["total_cents"]) == (7500, 2500, 12000)
    assert mttr_by_equipment(store)[0]["mttr_minutes"] == 96
    availability = availability_by_equipment(store)
    assert availability[0]["availability_bp"] == 9000
    assert availability[0]["lost_kg"] == 4200
    assert downtime_by_kind(store, "2026-12")[0]["downtime_minutes"] == 96
    assert downtime_by_cause(store)[0]["cause"] == "mechanical"
    low = low_stock_report(store)
    assert [(row["code"], row["stock_qty"], row["suggested_order_qty"]) for row in low] == [
        ("BRG-6205", 1, 6)
    ]
    assert low[0]["suggested_order_cents"] == 6000
    assert spare_value_by_category(store)[0]["value_cents"] == 1000
    consumption = spare_consumption_by_part(store)
    assert (consumption[0]["net_qty"], consumption[0]["net_cost_cents"]) == (3, 3000)
    movements = spare_movements_by_kind(store, "2026-12")
    assert [(row["kind"], row["net_qty"], row["net_value_cents"]) for row in movements] == [
        ("issue", -3, -3000)
    ]
    compliance = schedule_compliance(store, "2026-12-25")
    assert (compliance["active"], compliance["overdue"], compliance["compliance_bp"]) == (
        2,
        1,
        5000,
    )
    summary = maintenance_summary(store, "2026-12-25")
    assert summary["open_work_orders"] == 1
    assert summary["overdue_work_orders"] == 1
    assert summary["overdue_schedules"] == 1
    assert summary["low_stock_parts"] == 1
    assert summary["completed_cost_cents"] == 12000
    assert summary["spare_value_cents"] == 1000
    with pytest.raises(ValidationError, match="month must be YYYY-MM"):
        work_order_cost_by_month(store, "2026-13")
    with pytest.raises(ValidationError, match="month must be YYYY-MM"):
        downtime_by_kind(store, "Dec 2026")


def invoke_cli(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), "--actor", "cli-test", *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_maintenance_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    init = invoke_cli(capsys, db, "init")
    assert init == {"migrations": [*range(1, 69), 75, 76, 77]}
    invoke_cli(
        capsys, db, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds"
    )
    invoke_cli(
        capsys,
        db,
        "equipment",
        "add",
        "--code",
        "BALER1",
        "--facility-id",
        "1",
        "--name",
        "Main baler",
        "--kind",
        "baler",
        "--installed-on",
        "2024-03-01",
    )
    invoke_cli(
        capsys,
        db,
        "spare-part",
        "add",
        "--code",
        "BRG-6205",
        "--facility-id",
        "1",
        "--name",
        "Bearing",
        "--category",
        "bearing",
        "--stock-qty",
        "4",
        "--reorder-point",
        "2",
        "--reorder-qty",
        "6",
        "--unit-cost-cents",
        "1000",
    )
    order = invoke_cli(
        capsys,
        db,
        "open-work-order",
        "--code",
        "WO-1",
        "--equipment-id",
        "1",
        "--title",
        "Bearing swap",
        "--priority",
        "high",
        "--opened-on",
        "2026-12-25",
    )
    assert order["due_on"] == "2026-12-28"
    assert order["status"] == "open"
    started = invoke_cli(capsys, db, "start-work-order", "--work-order-id", "1")
    assert started["status"] == "in_progress"
    issued = invoke_cli(
        capsys,
        db,
        "issue-spare",
        "--code",
        "WOP-1",
        "--work-order-id",
        "1",
        "--spare-part-id",
        "1",
        "--qty",
        "3",
        "--issued-on",
        "2026-12-25",
    )
    assert issued["stock_qty"] == 1
    assert issued["parts_cost_cents"] == 3000
    assert issued["reorder_needed"] is True
    downtime = invoke_cli(
        capsys,
        db,
        "record-downtime",
        "--code",
        "DT-1",
        "--equipment-id",
        "1",
        "--work-order-id",
        "1",
        "--kind",
        "breakdown",
        "--cause",
        "mechanical",
        "--occurred-on",
        "2026-12-25",
        "--start-minute",
        "600",
        "--duration-minutes",
        "96",
        "--planned-minutes",
        "960",
    )
    assert downtime["availability_bp"] == 9000
    done = invoke_cli(
        capsys,
        db,
        "complete-work-order",
        "--work-order-id",
        "1",
        "--closed-on",
        "2026-12-26",
        "--labour-minutes",
        "90",
        "--labour-rate-cents-per-hour",
        "6000",
    )
    assert done["total_cost_cents"] == 12000
    assert done["downtime_minutes"] == 96
    low = invoke_cli(capsys, db, "low-stock")
    parts = low["parts"]
    assert isinstance(parts, list)
    assert parts[0]["code"] == "BRG-6205"
    report = invoke_cli(capsys, db, "maintenance-report", "--on", "2026-12-26")
    assert report["completed_cost_cents"] == 12000
    assert report["low_stock_parts"] == 1
    availability = invoke_cli(capsys, db, "availability-report")
    equipment = availability["equipment"]
    assert isinstance(equipment, list)
    assert equipment[0]["availability_bp"] == 9000
    assert permission_for_command("issue-spare", None) == "maintenance.write"
    assert permission_for_command("maintenance-report", None) == "report.view"
    assert permission_for_command("spare-part", "list") == "record.read"
    assert permission_for_command("spare-part", "update") == "record.write"
    with pytest.raises(SystemExit):  # argparse: update has no --status flag
        main(["--db", str(db), "work-order", "update", "1", "--status", "open"])


def test_maintenance_import_validation_inherited(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    make_spare(store, registry, ids)
    payload = export_data(store, registry)
    tables = payload["tables"]
    assert isinstance(tables, dict)
    for table in ("maintenance_schedules", "spare_parts", "downtime_events"):
        assert table in tables
    bad_status = {
        "format": "sortmark-export-1",
        "tables": {
            "spare_parts": [
                {
                    "id": 99,
                    "code": "BAD1",
                    "facility_id": ids["facility_id"],
                    "name": "Bad",
                    "status": "lost",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="status must be one of"):
        import_data(store, registry, bad_status)
    bad_column = {
        "format": "sortmark-export-1",
        "tables": {"spare_parts": [{"id": 98, "code": "BAD2", "secret": "x"}]},
    }
    with pytest.raises(ValidationError, match="unknown column"):
        import_data(store, registry, bad_column)
    rows = store.query("SELECT code, stock_qty FROM spare_parts ORDER BY id")
    assert rows == [{"code": "BRG-6205", "stock_qty": 4}]
