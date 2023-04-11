"""Shift rostering, gate passes, vehicles, visitors and reports."""

import pytest

from sortmark.app import build_registry
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.gate import (
    check_in_vehicle,
    check_out_vehicle,
    expire_gate_passes,
    issue_gate_pass,
    pass_valid_on,
    payload_kg,
    revoke_gate_pass,
)
from sortmark.people import activate_user, assign_role
from sortmark.people_reports import (
    active_passes,
    gate_movements_by_day,
    overdue_passes,
    pass_status_counts,
    passes_expiring_within,
    shift_minutes_by_facility_week,
    vehicles_on_site,
    vehicles_on_site_by_facility,
    visitors_on_site_by_facility,
)
from sortmark.records import create_record
from sortmark.schema_people import PEOPLE_MIGRATIONS
from sortmark.shift_reports import (
    crew_on_line,
    understaffed_check,
    weekly_minutes,
    weekly_overtime_minutes,
)
from sortmark.shift_rules import (
    gross_minutes,
    intervals_overlap,
    net_minutes,
    overtime_minutes,
    regular_minutes,
    shift_interval,
    shift_net_minutes,
    shift_pay_cents,
)
from sortmark.shifts import (
    cancel_shift,
    complete_shift,
    confirm_shift,
    find_overlaps,
    mark_no_show,
    schedule_shift,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.visitors import (
    overdue_visitors,
    sign_in_visitor,
    sign_out_visitor,
    visitor_dwell_minutes,
)


def seed(store: Store) -> tuple[SpecRegistry, dict[str, int]]:
    registry = build_registry()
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


def roster(
    ids: dict[str, int],
    code: str,
    user: str = "u1",
    shift_date: str = "2026-12-28",
    start: int = 360,
    end: int = 840,
    **extra: object,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "user_id": ids[user],
        "facility_id": ids["mrf1"],
        "line_id": ids["line1"],
        "shift_date": shift_date,
        "start_minute": start,
        "end_minute": end,
    }
    values.update(extra)
    return values


def test_schedule_shift_and_overlap_rules(store: Store) -> None:
    registry, ids = seed(store)
    shift = schedule_shift(store, registry, roster(ids, "S1", break_minutes=30))
    assert shift["status"] == "scheduled"
    assert shift_net_minutes(shift) == 450
    with pytest.raises(ConflictError, match="overlaps existing shift"):
        schedule_shift(store, registry, roster(ids, "S2", start=800, end=1200))
    # Back-to-back and another user at the same time are both fine.
    schedule_shift(store, registry, roster(ids, "S3", start=840, end=1320))
    schedule_shift(store, registry, roster(ids, "S4", user="u2"))
    overlaps = find_overlaps(store, ids["u1"], "2026-12-28", 700, 900)
    assert [row["code"] for row in overlaps] == ["S1", "S3"]
    assert find_overlaps(
        store, ids["u1"], "2026-12-28", 700, 900, exclude_shift_id=int(str(shift["id"]))
    ) == [row for row in overlaps if row["code"] == "S3"]


def test_schedule_overnight_spill_and_cancellation(store: Store) -> None:
    registry, ids = seed(store)
    night = schedule_shift(store, registry, roster(ids, "N1", start=1320, end=360, kind="night"))
    with pytest.raises(ConflictError, match="overlaps"):
        schedule_shift(
            store, registry, roster(ids, "E1", shift_date="2026-12-29", start=300, end=780)
        )
    schedule_shift(store, registry, roster(ids, "E2", shift_date="2026-12-29", start=360, end=840))
    cancel_shift(store, registry, int(str(night["id"])))
    schedule_shift(store, registry, roster(ids, "E3", shift_date="2026-12-29", start=300, end=355))


def test_schedule_shift_rejects_bad_assignments(store: Store) -> None:
    registry, ids = seed(store)
    with pytest.raises(ConflictError, match="belongs to another facility"):
        schedule_shift(store, registry, roster(ids, "X1", facility_id=ids["mrf2"]))
    other_line = create_record(
        store,
        registry,
        "line",
        {"code": "L2", "facility_id": ids["mrf2"], "name": "Line 2", "capacity_kg_per_hour": 1000},
    )
    with pytest.raises(ConflictError, match="line L2 belongs to another facility"):
        schedule_shift(store, registry, roster(ids, "X2", line_id=int(str(other_line["id"]))))
    with pytest.raises(ValidationError, match="break_minutes must be shorter"):
        schedule_shift(store, registry, roster(ids, "X3", break_minutes=480))
    invited = create_record(
        store,
        registry,
        "user",
        {"code": "U9", "name": "New", "email": "u9@example.com", "facility_id": ids["mrf1"]},
    )
    ids["u9"] = int(str(invited["id"]))
    with pytest.raises(ConflictError, match="user U9 is not active"):
        schedule_shift(store, registry, roster(ids, "X4", user="u9"))


def test_shift_lifecycle_transitions(store: Store) -> None:
    registry, ids = seed(store)
    shift = schedule_shift(store, registry, roster(ids, "S1"))
    shift_id = int(str(shift["id"]))
    with pytest.raises(TransitionError, match="scheduled -> completed"):
        complete_shift(store, registry, shift_id)
    assert confirm_shift(store, registry, shift_id)["status"] == "confirmed"
    assert complete_shift(store, registry, shift_id)["status"] == "completed"
    with pytest.raises(TransitionError, match="completed -> cancelled"):
        cancel_shift(store, registry, shift_id)
    other = schedule_shift(store, registry, roster(ids, "S2", user="u2"))
    confirm_shift(store, registry, int(str(other["id"])))
    assert mark_no_show(store, registry, int(str(other["id"])))["status"] == "no_show"


def test_crew_on_line_and_understaffed(store: Store) -> None:
    registry, ids = seed(store)
    schedule_shift(store, registry, roster(ids, "S2", user="u2", start=840, end=1320))
    schedule_shift(store, registry, roster(ids, "S1", user="u1"))
    cancelled = schedule_shift(store, registry, roster(ids, "S3", user="u3"))
    cancel_shift(store, registry, int(str(cancelled["id"])))
    crew = crew_on_line(store, ids["line1"], "2026-12-28")
    assert [(row["shift_code"], row["user_code"]) for row in crew] == [
        ("S1", "U1"),
        ("S2", "U2"),
    ]
    assert understaffed_check(store, ids["line1"], "2026-12-28", 3) == {
        "line_id": ids["line1"],
        "shift_date": "2026-12-28",
        "required_crew": 3,
        "assigned_crew": 2,
        "shortfall": 1,
        "understaffed": True,
    }
    check = understaffed_check(store, ids["line1"], "2026-12-28", 2)
    assert check["shortfall"] == 0
    assert check["understaffed"] is False
    assert understaffed_check(store, ids["line1"], "2026-12-29", 1)["assigned_crew"] == 0


def test_weekly_minutes_and_overtime(store: Store) -> None:
    registry, ids = seed(store)
    # Mon 2026-12-28 .. Sun 2027-01-03: five 450-net shifts + one night.
    for index, day in enumerate(
        ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01")
    ):
        schedule_shift(store, registry, roster(ids, f"W{index}", shift_date=day, break_minutes=30))
    schedule_shift(
        store,
        registry,
        roster(ids, "WN", shift_date="2027-01-02", start=1320, end=360, kind="night"),
    )
    cancelled = schedule_shift(store, registry, roster(ids, "WX", shift_date="2027-01-03"))
    cancel_shift(store, registry, int(str(cancelled["id"])))
    schedule_shift(store, registry, roster(ids, "NEXT", shift_date="2027-01-04"))
    assert weekly_minutes(store, ids["u1"], "2026-12-28") == 5 * 450 + 480
    assert weekly_overtime_minutes(store, ids["u1"], "2026-12-28") == 2730 - 2400
    assert weekly_overtime_minutes(store, ids["u1"], "2026-12-28", standard_week=3000) == 0
    assert weekly_minutes(store, ids["u2"], "2026-12-28") == 0


def test_shift_minutes_by_facility_week_report(store: Store) -> None:
    registry, ids = seed(store)
    schedule_shift(store, registry, roster(ids, "S1", break_minutes=30))  # net 450
    schedule_shift(store, registry, roster(ids, "S2", user="u2", start=360, end=960))  # net 600
    schedule_shift(
        store, registry, roster(ids, "S3", user="u3", shift_date="2027-01-05")
    )  # outside week
    rows = shift_minutes_by_facility_week(store, "2026-12-28")
    assert rows == [
        {
            "facility_id": ids["mrf1"],
            "shifts": 2,
            "users": 2,
            "net_minutes": 1050,
            "overtime_minutes": 120,
        }
    ]
    assert shift_minutes_by_facility_week(store, "2027-02-01") == []


def make_pass(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    code: str,
    valid_from: str = "2026-12-28",
    valid_to: str = "2026-12-30",
    facility: str = "mrf1",
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "gate-pass",
        {
            "code": code,
            "facility_id": ids[facility],
            "party_id": ids["party1"],
            "holder_name": f"Holder {code}",
            "purpose": "delivery",
            "valid_from": valid_from,
            "valid_to": valid_to,
        },
    )


def test_issue_gate_pass_and_validity_window(store: Store) -> None:
    registry, ids = seed(store)
    gate_pass = make_pass(store, registry, ids, "GP1")
    assert pass_valid_on(gate_pass, "2026-12-29") is False  # still draft
    issued = issue_gate_pass(store, registry, int(str(gate_pass["id"])), on_date="2026-12-27")
    assert issued["status"] == "issued"
    assert pass_valid_on(issued, "2026-12-27") is False
    assert pass_valid_on(issued, "2026-12-28") is True
    assert pass_valid_on(issued, "2026-12-30") is True
    assert pass_valid_on(issued, "2026-12-31") is False
    with pytest.raises(TransitionError, match="issued -> issued"):
        issue_gate_pass(store, registry, int(str(gate_pass["id"])), on_date="2026-12-28")


def test_issue_gate_pass_rejects_bad_windows(store: Store) -> None:
    registry, ids = seed(store)
    reversed_pass = make_pass(store, registry, ids, "GP1", "2026-12-30", "2026-12-28")
    with pytest.raises(ConflictError, match="window ends before it starts"):
        issue_gate_pass(store, registry, int(str(reversed_pass["id"])), on_date="2026-12-27")
    ended = make_pass(store, registry, ids, "GP2", "2026-12-20", "2026-12-22")
    with pytest.raises(ConflictError, match="window already ended"):
        issue_gate_pass(store, registry, int(str(ended["id"])), on_date="2026-12-23")
    suspended = make_pass(store, registry, ids, "GP3", facility="mrf2")
    transition_record(store, registry, "facility", ids["mrf2"], "suspended")
    with pytest.raises(ConflictError, match="facility MRF2 is not active"):
        issue_gate_pass(store, registry, int(str(suspended["id"])), on_date="2026-12-28")


def test_revoke_and_expire_gate_passes(store: Store) -> None:
    registry, ids = seed(store)
    first = make_pass(store, registry, ids, "GP1", "2026-12-20", "2026-12-22")
    second = make_pass(store, registry, ids, "GP2", "2026-12-20", "2026-12-25")
    third = make_pass(store, registry, ids, "GP3", "2026-12-20", "2027-01-10")
    for gate_pass in (first, second, third):
        issue_gate_pass(store, registry, int(str(gate_pass["id"])), on_date="2026-12-20")
    assert [row["code"] for row in overdue_passes(store, "2026-12-26")] == ["GP1", "GP2"]
    expired = expire_gate_passes(store, registry, on_date="2026-12-26")
    assert expired == [int(str(first["id"])), int(str(second["id"]))]
    assert expire_gate_passes(store, registry, on_date="2026-12-26") == []
    revoked = revoke_gate_pass(store, registry, int(str(third["id"])))
    assert revoked["status"] == "revoked"
    assert pass_status_counts(store, ids["mrf1"]) == [
        {"status": "expired", "passes": 2},
        {"status": "revoked", "passes": 1},
    ]


def test_pass_expiry_and_active_reports(store: Store) -> None:
    registry, ids = seed(store)
    soon = make_pass(store, registry, ids, "GP1", "2026-12-28", "2026-12-30")
    later = make_pass(store, registry, ids, "GP2", "2026-12-28", "2027-01-20")
    other = make_pass(store, registry, ids, "GP3", "2026-12-28", "2026-12-29", facility="mrf2")
    for gate_pass in (soon, later, other):
        issue_gate_pass(store, registry, int(str(gate_pass["id"])), on_date="2026-12-28")
    expiring = passes_expiring_within(store, "2026-12-28", 3)
    assert [row["code"] for row in expiring] == ["GP3", "GP1"]
    assert [row["code"] for row in active_passes(store, ids["mrf1"], "2026-12-29")] == [
        "GP1",
        "GP2",
    ]
    assert active_passes(store, ids["mrf1"], "2026-12-27") == []


def make_vehicle(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "AB12CDE"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "vehicle",
        {
            "code": code,
            "party_id": ids["party1"],
            "kind": "rigid",
            "capacity_kg": 12000,
            "tare_kg": 8000,
        },
    )


def test_payload_kg_exact_and_checks() -> None:
    assert payload_kg(20000, 8000, 12000) == 12000
    assert payload_kg(8000, 8000, 12000) == 0
    with pytest.raises(ValidationError, match="below tare_kg"):
        payload_kg(7999, 8000, 12000)
    with pytest.raises(ConflictError, match="payload 12001 kg exceeds capacity 12000 kg"):
        payload_kg(20001, 8000, 12000)


def test_vehicle_check_in_out_and_movements(store: Store) -> None:
    registry, ids = seed(store)
    vehicle = make_vehicle(store, registry, ids)
    vehicle_id = int(str(vehicle["id"]))
    checked_in = check_in_vehicle(
        store, registry, vehicle_id, ids["mrf1"], gross_kg=18500, at="2026-12-28T07:30:00"
    )
    assert checked_in["status"] == "on_site"
    assert checked_in["facility_id"] == ids["mrf1"]
    assert checked_in["last_gross_kg"] == 18500
    assert checked_in["last_payload_kg"] == 10500
    assert checked_in["checked_in_at"] == "2026-12-28T07:30:00"
    with pytest.raises(ConflictError, match="already on site"):
        check_in_vehicle(
            store, registry, vehicle_id, ids["mrf1"], gross_kg=9000, at="2026-12-28T08:00:00"
        )
    with pytest.raises(ValidationError, match="precedes check-in"):
        check_out_vehicle(store, registry, vehicle_id, gross_kg=8100, at="2026-12-28T07:00:00")
    checked_out = check_out_vehicle(
        store, registry, vehicle_id, gross_kg=8100, at="2026-12-28T09:15:00"
    )
    assert checked_out["status"] == "off_site"
    assert checked_out["last_payload_kg"] == 100
    assert checked_out["checked_out_at"] == "2026-12-28T09:15:00"
    movements = store.query(
        "SELECT direction, gross_kg, payload_kg, moved_at FROM gate_movements ORDER BY id"
    )
    assert movements == [
        {
            "direction": "in",
            "gross_kg": 18500,
            "payload_kg": 10500,
            "moved_at": "2026-12-28T07:30:00",
        },
        {
            "direction": "out",
            "gross_kg": 8100,
            "payload_kg": 100,
            "moved_at": "2026-12-28T09:15:00",
        },
    ]
    with pytest.raises(ConflictError, match="is not on site"):
        check_out_vehicle(store, registry, vehicle_id, gross_kg=8100, at="2026-12-28T10:00:00")


def test_vehicle_check_in_weight_and_facility_rules(store: Store) -> None:
    registry, ids = seed(store)
    vehicle = make_vehicle(store, registry, ids)
    vehicle_id = int(str(vehicle["id"]))
    with pytest.raises(ConflictError, match="exceeds capacity"):
        check_in_vehicle(
            store, registry, vehicle_id, ids["mrf1"], gross_kg=20001, at="2026-12-28T07:30:00"
        )
    with pytest.raises(ValidationError, match="below tare_kg"):
        check_in_vehicle(
            store, registry, vehicle_id, ids["mrf1"], gross_kg=7000, at="2026-12-28T07:30:00"
        )
    transition_record(store, registry, "facility", ids["mrf2"], "suspended")
    with pytest.raises(ConflictError, match="facility MRF2 is not active"):
        check_in_vehicle(
            store, registry, vehicle_id, ids["mrf2"], gross_kg=9000, at="2026-12-28T07:30:00"
        )
    assert vehicles_on_site(store, ids["mrf1"]) == []


def test_vehicle_check_in_requires_valid_pass(store: Store) -> None:
    registry, ids = seed(store)
    vehicle = make_vehicle(store, registry, ids)
    vehicle_id = int(str(vehicle["id"]))
    draft = make_pass(store, registry, ids, "GP1")
    with pytest.raises(ConflictError, match="is not valid on 2026-12-28"):
        check_in_vehicle(
            store,
            registry,
            vehicle_id,
            ids["mrf1"],
            gross_kg=9000,
            at="2026-12-28T07:30:00",
            pass_id=int(str(draft["id"])),
        )
    other_facility = make_pass(store, registry, ids, "GP2", facility="mrf2")
    issue_gate_pass(store, registry, int(str(other_facility["id"])), on_date="2026-12-28")
    with pytest.raises(ConflictError, match="is for another facility"):
        check_in_vehicle(
            store,
            registry,
            vehicle_id,
            ids["mrf1"],
            gross_kg=9000,
            at="2026-12-28T07:30:00",
            pass_id=int(str(other_facility["id"])),
        )
    issue_gate_pass(store, registry, int(str(draft["id"])), on_date="2026-12-28")
    checked_in = check_in_vehicle(
        store,
        registry,
        vehicle_id,
        ids["mrf1"],
        gross_kg=15000,
        at="2026-12-28T07:30:00",
        pass_id=int(str(draft["id"])),
    )
    assert checked_in["last_payload_kg"] == 7000
    movement = store.query_one("SELECT pass_id FROM gate_movements")
    assert movement is not None and movement["pass_id"] == int(str(draft["id"]))


def test_gate_movement_and_on_site_reports(store: Store) -> None:
    registry, ids = seed(store)
    first = make_vehicle(store, registry, ids, "AA11")
    second = make_vehicle(store, registry, ids, "BB22")
    check_in_vehicle(
        store,
        registry,
        int(str(first["id"])),
        ids["mrf1"],
        gross_kg=18500,
        at="2026-12-28T07:30:00",
    )
    check_in_vehicle(
        store,
        registry,
        int(str(second["id"])),
        ids["mrf1"],
        gross_kg=12000,
        at="2026-12-28T08:00:00",
    )
    check_out_vehicle(
        store, registry, int(str(first["id"])), gross_kg=8100, at="2026-12-28T09:15:00"
    )
    check_in_vehicle(
        store, registry, int(str(first["id"])), ids["mrf1"], gross_kg=9000, at="2026-12-29T07:00:00"
    )
    assert [row["code"] for row in vehicles_on_site(store, ids["mrf1"])] == ["BB22", "AA11"]
    assert vehicles_on_site_by_facility(store) == [
        {"facility_id": ids["mrf1"], "vehicles": 2, "payload_kg": 4000 + 1000}
    ]
    assert gate_movements_by_day(store, ids["mrf1"], "2026-12-28", "2026-12-29") == [
        {
            "day": "2026-12-28",
            "direction": "in",
            "movements": 2,
            "payload_kg": 14500,
            "gross_kg": 30500,
        },
        {
            "day": "2026-12-28",
            "direction": "out",
            "movements": 1,
            "payload_kg": 100,
            "gross_kg": 8100,
        },
        {
            "day": "2026-12-29",
            "direction": "in",
            "movements": 1,
            "payload_kg": 1000,
            "gross_kg": 9000,
        },
    ]
    assert gate_movements_by_day(store, ids["mrf2"], "2026-12-28", "2026-12-29") == []


def make_visitor(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str, host: str = "u1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "visitor",
        {
            "code": code,
            "facility_id": ids["mrf1"],
            "host_user_id": ids[host],
            "name": f"Visitor {code}",
            "company": "Audit LLP",
            "purpose": "inspection",
        },
    )


def test_visitor_sign_in_out_and_dwell(store: Store) -> None:
    registry, ids = seed(store)
    visitor = make_visitor(store, registry, ids, "V1")
    visitor_id = int(str(visitor["id"]))
    assert visitor_dwell_minutes(visitor, "2026-12-28T12:00:00") == 0
    signed_in = sign_in_visitor(store, registry, visitor_id, at="2026-12-28T09:00:00")
    assert signed_in["status"] == "signed_in"
    assert signed_in["signed_in_at"] == "2026-12-28T09:00:00"
    assert visitor_dwell_minutes(signed_in, "2026-12-28T10:30:00") == 90
    with pytest.raises(ConflictError, match="is not expected"):
        sign_in_visitor(store, registry, visitor_id, at="2026-12-28T10:00:00")
    with pytest.raises(ValidationError, match="precedes sign-in"):
        sign_out_visitor(store, registry, visitor_id, at="2026-12-28T08:59:00")
    signed_out = sign_out_visitor(store, registry, visitor_id, at="2026-12-28T11:45:00")
    assert signed_out["status"] == "signed_out"
    assert visitor_dwell_minutes(signed_out, "2026-12-29T09:00:00") == 165
    with pytest.raises(ConflictError, match="is not signed in"):
        sign_out_visitor(store, registry, visitor_id, at="2026-12-28T12:00:00")
    with pytest.raises(ValidationError, match="end time precedes"):
        visitor_dwell_minutes(signed_in, "2026-12-28T08:00:00")


def test_visitor_requires_active_host(store: Store) -> None:
    registry, ids = seed(store)
    invited = create_record(
        store,
        registry,
        "user",
        {"code": "U9", "name": "New", "email": "u9@example.com", "facility_id": ids["mrf1"]},
    )
    ids["u9"] = int(str(invited["id"]))
    visitor = make_visitor(store, registry, ids, "V1", host="u9")
    with pytest.raises(ConflictError, match="host U9 is not active"):
        sign_in_visitor(store, registry, int(str(visitor["id"])), at="2026-12-28T09:00:00")


def test_overdue_visitors_and_on_site_report(store: Store) -> None:
    registry, ids = seed(store)
    early = make_visitor(store, registry, ids, "V1")
    boundary = make_visitor(store, registry, ids, "V2", host="u2")
    recent = make_visitor(store, registry, ids, "V3", host="u3")
    sign_in_visitor(store, registry, int(str(early["id"])), at="2026-12-28T08:00:00")
    sign_in_visitor(store, registry, int(str(boundary["id"])), at="2026-12-28T09:00:00")
    sign_in_visitor(store, registry, int(str(recent["id"])), at="2026-12-28T16:30:00")
    # At 17:00 with a 480-minute dwell, V2 is exactly at the limit.
    overdue = overdue_visitors(store, "2026-12-28T17:00:00")
    assert [row["code"] for row in overdue] == ["V1"]
    overdue = overdue_visitors(store, "2026-12-28T17:01:00")
    assert [row["code"] for row in overdue] == ["V1", "V2"]
    assert overdue_visitors(store, "2026-12-28T17:01:00", max_dwell_minutes=30)[-1]["code"] == "V3"
    assert visitors_on_site_by_facility(store) == [{"facility_id": ids["mrf1"], "visitors": 3}]
    sign_out_visitor(store, registry, int(str(early["id"])), at="2026-12-28T17:05:00")
    assert [row["code"] for row in overdue_visitors(store, "2026-12-28T17:06:00")] == ["V2"]
    assert visitors_on_site_by_facility(store) == [{"facility_id": ids["mrf1"], "visitors": 2}]
