"""Collections arithmetic, operations, reports and CLI wiring."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_collections_specs import (
    collections_registry,
    collections_store,
    seed_base,
    seed_round,
)

from sortmark.cli_collections import COLLECTIONS_COMMAND_PERMISSIONS, add_collections_commands
from sortmark.collections import (
    collect_service_point,
    collect_stop,
    complete_container_delivery,
    complete_crew_shift,
    complete_round,
    completion_bp,
    container_fill_bp,
    kg_per_stop,
    miss_stop,
    missed_rate_bp,
    net_weight_kg,
    next_due_date,
    overdue_days,
    overtime_minutes,
    reschedule_missed,
    start_round,
    weigh_round,
    yield_bp,
)
from sortmark.collections_reports import collections_report
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return collections_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = collections_store(tmp_path / "collections-logic.db")
    yield opened
    opened.close()


def test_completion_yield_and_kg_per_stop() -> None:
    assert completion_bp(3, 4) == 7500
    assert completion_bp(0, 0) == 0
    assert yield_bp(1800, 2000) == 9000
    assert yield_bp(2100, 2000) == 10500
    assert kg_per_stop(1800, 3) == 600
    assert kg_per_stop(1000, 3) == 333
    with pytest.raises(ValidationError):
        completion_bp(5, 4)
    with pytest.raises(ValidationError):
        kg_per_stop(100, 0)


def test_missed_rate_and_container_fill() -> None:
    assert missed_rate_bp(1, 4) == 2500
    assert missed_rate_bp(0, 0) == 0
    assert container_fill_bp(6000, 8000) == 7500
    assert container_fill_bp(0, 8000) == 0
    with pytest.raises(ValidationError):
        container_fill_bp(8001, 8000)


def test_net_weight_overtime_and_due_dates() -> None:
    assert net_weight_kg(18000, 16000) == 2000
    assert overtime_minutes(480) == 0
    assert overtime_minutes(540) == 60
    assert next_due_date("2027-01-06", 7) == "2027-01-13"
    assert overdue_days("2027-01-13", "2027-01-15") == 2
    assert overdue_days("2027-01-13", "2027-01-10") == 0
    with pytest.raises(ValidationError):
        net_weight_kg(100, 101)


def seed_stop(
    store: Store, registry: SpecRegistry, round_id: int, code: str, sequence: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "collection-stop",
        {
            "code": code,
            "round_id": round_id,
            "customer": f"Customer {sequence}",
            "address": f"{sequence} High Street",
            "sequence": sequence,
            "expected_kg": 500,
        },
    )


def test_round_collect_miss_and_complete_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    stops = [
        seed_stop(store, registry, row_int(round_row, "id"), f"STOP-{n}", n) for n in range(1, 5)
    ]
    with pytest.raises(ConflictError, match="is planned"):
        collect_stop(store, registry, row_int(stops[0], "id"), collected_kg=600)
    started = start_round(store, registry, row_int(round_row, "id"))
    assert started["status"] == "in_progress"
    for stop, kg in zip(stops[:3], (600, 550, 650), strict=True):
        collect_stop(store, registry, row_int(stop, "id"), collected_kg=kg)
    missed = miss_stop(
        store,
        registry,
        row_int(stops[3], "id"),
        code="MISS-1",
        reported_on="2027-01-06",
        reason="blocked",
    )
    record = missed["missed_collection"]
    assert isinstance(record, dict)
    assert record["reason"] == "blocked"
    assert record["party_id"] == ids["party_id"]
    completed = complete_round(store, registry, row_int(round_row, "id"))
    assert completed["completion_bp"] == 7500
    assert completed["yield_bp"] == 9000
    stored = completed["round"]
    assert isinstance(stored, dict)
    assert stored["completed_stops"] == 3
    assert stored["collected_kg"] == 1800


def test_complete_round_refuses_pending_stops(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    seed_stop(store, registry, row_int(round_row, "id"), "STOP-1", 1)
    start_round(store, registry, row_int(round_row, "id"))
    with pytest.raises(ConflictError, match="1 pending stops"):
        complete_round(store, registry, row_int(round_row, "id"))
    assert get_record(store, registry, "collection-round", row_int(round_row, "id"))["status"] == (
        "in_progress"
    )


def seed_container(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "container-asset",
        {
            "code": "SKIP-1",
            "facility_id": ids["facility_id"],
            "kind": "skip",
            "capacity_kg": 8000,
            "location": "Yard",
        },
    )


def test_container_delivery_lifecycle(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    container = seed_container(store, registry, ids)
    delivery = create_record(
        store,
        registry,
        "container-delivery",
        {
            "code": "DEL-1",
            "container_id": row_int(container, "id"),
            "party_id": ids["party_id"],
            "delivered_on": "2027-01-07",
            "action": "deliver",
        },
    )
    completed = complete_container_delivery(store, registry, row_int(delivery, "id"))
    stored = completed["container"]
    assert isinstance(stored, dict)
    assert stored["status"] == "on_site"
    assert stored["party_id"] == ids["party_id"]
    exchange = create_record(
        store,
        registry,
        "container-delivery",
        {
            "code": "DEL-2",
            "container_id": row_int(container, "id"),
            "party_id": ids["party_id"],
            "delivered_on": "2027-01-14",
            "action": "exchange",
            "quantity_kg": 6000,
        },
    )
    exchanged = complete_container_delivery(store, registry, row_int(exchange, "id"))
    stored = exchanged["container"]
    assert isinstance(stored, dict)
    assert stored["status"] == "available"
    assert stored["current_kg"] == 0


def test_weigh_round_and_reschedule_missed(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    start_round(store, registry, row_int(round_row, "id"))
    weighed = weigh_round(
        store,
        registry,
        row_int(round_row, "id"),
        code="WEIGH-1",
        weighed_on="2027-01-06",
        gross_kg=17800,
        tare_kg=16000,
    )
    assert weighed["net_kg"] == 1800
    assert weighed["variance_kg"] == 1800
    missed = create_record(
        store,
        registry,
        "missed-collection",
        {
            "code": "MISS-1",
            "round_id": row_int(round_row, "id"),
            "party_id": ids["party_id"],
            "reported_on": "2027-01-06",
            "reason": "blocked",
        },
    )
    rescheduled = reschedule_missed(
        store, registry, row_int(missed, "id"), rescheduled_on="2027-01-08"
    )
    assert rescheduled["status"] == "rescheduled"
    assert rescheduled["rescheduled_on"] == "2027-01-08"


def test_crew_shift_and_service_point_collection(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    crew = create_record(
        store,
        registry,
        "collection-crew",
        {
            "code": "CREW-1",
            "facility_id": ids["facility_id"],
            "member": "Alex Loader",
            "shift_on": "2027-01-06",
        },
    )
    worked = complete_crew_shift(store, registry, row_int(crew, "id"), minutes_worked=540)
    assert worked["overtime_minutes"] == 60
    point = create_record(
        store,
        registry,
        "service-point",
        {
            "code": "POINT-1",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "label": "Bakery rear",
            "material_id": ids["material_id"],
            "frequency_days": 7,
        },
    )
    collected = collect_service_point(
        store, registry, row_int(point, "id"), collected_on="2027-01-06"
    )
    assert collected["next_due_on"] == "2027-01-13"
    with pytest.raises(ValidationError, match="before the last"):
        collect_service_point(store, registry, row_int(point, "id"), collected_on="2027-01-05")


def test_collections_report_exact_aggregates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    stops = [
        seed_stop(store, registry, row_int(round_row, "id"), f"STOP-{n}", n) for n in range(1, 5)
    ]
    start_round(store, registry, row_int(round_row, "id"))
    for stop, kg in zip(stops[:3], (600, 550, 650), strict=True):
        collect_stop(store, registry, row_int(stop, "id"), collected_kg=kg)
    miss_stop(
        store,
        registry,
        row_int(stops[3], "id"),
        code="MISS-1",
        reported_on="2027-01-06",
        reason="blocked",
    )
    complete_round(store, registry, row_int(round_row, "id"))
    weigh_round(
        store,
        registry,
        row_int(round_row, "id"),
        code="WEIGH-1",
        weighed_on="2027-01-06",
        gross_kg=17800,
        tare_kg=16000,
    )
    crew = create_record(
        store,
        registry,
        "collection-crew",
        {
            "code": "CREW-1",
            "facility_id": ids["facility_id"],
            "member": "Alex Loader",
            "shift_on": "2027-01-06",
        },
    )
    complete_crew_shift(store, registry, row_int(crew, "id"), minutes_worked=540)
    point = create_record(
        store,
        registry,
        "service-point",
        {
            "code": "POINT-1",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "label": "Bakery rear",
            "material_id": ids["material_id"],
            "frequency_days": 7,
            "last_collected_on": "2027-01-01",
            "next_due_on": "2027-01-08",
        },
    )
    assert point["next_due_on"] == "2027-01-08"
    report = collections_report(store, registry, on_date="2027-01-10")
    assert report["completion_bp"] == 7500
    assert report["missed_rate_bp"] == 2500
    assert report["missed"] == [
        {"reason": "blocked", "reports": 1, "open": 1, "rescheduled": 0, "collected": 0}
    ]
    assert report["crew_hours"] == [
        {"member": "Alex Loader", "shifts": 1, "minutes_worked": 540, "overtime_minutes": 60}
    ]
    due = report["service_points_due"]
    assert isinstance(due, list)
    assert due[0]["code"] == "POINT-1"
    assert due[0]["overdue_days"] == 2
    assert report["weighings"] == [{"round_id": 1, "weighings": 1, "net_kg": 1800}]
    rounds = report["rounds"]
    assert isinstance(rounds, list)
    assert rounds[0]["kg_per_stop"] == 600


def test_collections_cli_commands_and_permissions() -> None:
    parser = argparse.ArgumentParser(prog="sortmark")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_collections_commands(subparsers)
    assert set(subparsers.choices) == set(COLLECTIONS_COMMAND_PERMISSIONS)
    assert COLLECTIONS_COMMAND_PERMISSIONS == {
        "start-round": "collections.write",
        "collect-stop": "collections.write",
        "miss-stop": "collections.write",
        "complete-round": "collections.write",
        "complete-container-delivery": "collections.write",
        "weigh-round": "collections.write",
        "reschedule-missed": "collections.write",
        "complete-crew-shift": "collections.write",
        "collect-service-point": "collections.write",
        "collections-report": "report.view",
    }
