"""Maintenance logic: exact pure rules and transactional operations."""

import pytest

from sortmark.errors import ValidationError
from sortmark.maintenance import (
    availability_bp,
    cost_variance_bp,
    downtime_end_minute,
    downtime_share_bp,
    due_on_for_priority,
    escalated_priority,
    labour_cost_cents,
    mtbf_minutes,
    mttr_minutes,
    next_due_on,
    parts_line_cost_cents,
    priority_at_rank,
    priority_rank,
    reorder_needed,
    schedule_due,
    stock_value_cents,
    suggested_reorder_qty,
    weighted_average_cost_cents,
    work_order_cost,
    work_order_days_overdue,
)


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
