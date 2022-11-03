"""Shift rostering, gate passes, vehicles, visitors and reports."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_people import register_people
from sortmark.errors import ValidationError
from sortmark.people import activate_user, assign_role
from sortmark.records import create_record
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.shifts import (
    gross_minutes,
    intervals_overlap,
    net_minutes,
    overtime_minutes,
    regular_minutes,
    shift_interval,
    shift_net_minutes,
    shift_pay_cents,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed(store: Store) -> tuple[SpecRegistry, dict[str, int]]:
    registry = build_registry()
    register_people(registry)
    store.migrate(PEOPLE_MIGRATIONS)
    ids: dict[str, int] = {}
    for code, city in (("MRF1", "Leeds"), ("MRF2", "Hull")):
        facility = create_record(
            store, registry, "facility", {"code": code, "name": code, "city": city}
        )
        ids[code.lower()] = int(str(facility["id"]))
    line = create_record(
        store,
        registry,
        "line",
        {
            "code": "L1",
            "facility_id": ids["mrf1"],
            "name": "Line 1",
            "capacity_kg_per_hour": 5000,
        },
    )
    ids["line1"] = int(str(line["id"]))
    party = create_record(
        store, registry, "party", {"code": "HAUL1", "name": "Haulier", "kind": "haulier"}
    )
    ids["party1"] = int(str(party["id"]))
    role = create_record(
        store, registry, "role", {"code": "OPER", "name": "Operator", "permissions": "load.accept"}
    )
    ids["oper_role"] = int(str(role["id"]))
    for code in ("U1", "U2", "U3"):
        user = create_record(
            store,
            registry,
            "user",
            {
                "code": code,
                "name": f"User {code}",
                "email": f"{code.lower()}@example.com",
                "facility_id": ids["mrf1"],
            },
        )
        ids[code.lower()] = int(str(user["id"]))
        assign_role(store, registry, ids[code.lower()], ids["oper_role"], on_date="2026-12-20")
        activate_user(store, registry, ids[code.lower()])
    return registry, ids


def test_gross_and_net_minutes_exact() -> None:
    assert gross_minutes(360, 840) == 480  # 06:00-14:00
    assert gross_minutes(1320, 360) == 480  # 22:00-06:00 overnight
    assert gross_minutes(1320, 0) == 120  # 22:00-midnight
    assert gross_minutes(0, 1439) == 1439
    assert net_minutes(360, 840, 30) == 450
    assert net_minutes(1320, 360, 45) == 435
    assert net_minutes(360, 840) == 480
    row = {"start_minute": 840, "end_minute": 1320, "break_minutes": 20}
    assert shift_net_minutes(row) == 460


def test_shift_minute_validation() -> None:
    with pytest.raises(ValidationError, match="cannot equal"):
        gross_minutes(360, 360)
    with pytest.raises(ValidationError, match="at most 1439"):
        gross_minutes(360, 1440)
    with pytest.raises(ValidationError, match="at least 0"):
        gross_minutes(-1, 360)
    with pytest.raises(ValidationError, match="break_minutes must be shorter"):
        net_minutes(360, 840, 480)
    with pytest.raises(ValidationError, match="break_minutes must be at least 0"):
        net_minutes(360, 840, -1)


def test_overtime_and_regular_minutes() -> None:
    assert overtime_minutes(450) == 0
    assert overtime_minutes(480) == 0
    assert overtime_minutes(540) == 60
    assert overtime_minutes(600, standard=450) == 150
    assert regular_minutes(540) == 480
    assert regular_minutes(450) == 450
    assert regular_minutes(0) == 0


def test_shift_pay_cents_exact() -> None:
    assert shift_pay_cents(480, 1200) == 9600  # 8h at 12.00
    assert shift_pay_cents(540, 1200) == 11400  # +1h at 18.00
    assert shift_pay_cents(450, 1200) == 9000
    assert shift_pay_cents(0, 1200) == 0
    assert shift_pay_cents(480, 0) == 0
    assert shift_pay_cents(7, 1000) == 117  # 116.66 rounds half-up
    assert shift_pay_cents(1, 30) == 1  # exactly 0.5 cent rounds up
    assert shift_pay_cents(600, 1000, standard=450, overtime_bp=20000) == 12500
    with pytest.raises(ValidationError, match="hourly_rate_cents"):
        shift_pay_cents(480, -1)


def test_shift_intervals_and_overlap() -> None:
    day = shift_interval("2026-12-28", 360, 840)
    assert day[1] - day[0] == 480
    night = shift_interval("2026-12-28", 1320, 360)
    assert night[1] - night[0] == 480
    early_next = shift_interval("2026-12-29", 300, 780)
    assert intervals_overlap(night, early_next) is True
    back_to_back = shift_interval("2026-12-29", 360, 840)
    assert intervals_overlap(night, back_to_back) is False
    assert intervals_overlap(day, shift_interval("2026-12-28", 840, 1320)) is False
    assert intervals_overlap(day, shift_interval("2026-12-28", 839, 1320)) is True
