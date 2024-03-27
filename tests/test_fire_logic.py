"""Fire prevention arithmetic, operations, reports and CLI wiring."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_fire_specs import fire_registry, fire_store, seed_base, seed_zone

from sortmark.cli_fire import FIRE_COMMAND_PERMISSIONS, add_fire_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.fire import (
    alarm_pass_bp,
    clear_thermal_alarm,
    complete_fire_watch,
    contain_hot_load,
    extinguisher_due,
    hot_load_band,
    hydrant_adequate,
    next_service_date,
    pressure_ok,
    raise_thermal_alarm,
    record_alarm_test,
    service_extinguisher,
    set_zone_stock,
    sweep_overdue_extinguishers,
    thermal_severity,
    watch_checks_required,
    watch_coverage_bp,
    zone_risk_score,
    zone_stock_bp,
)
from sortmark.fire_reports import fire_report
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return fire_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = fire_store(tmp_path / "fire-logic.db")
    yield opened
    opened.close()


def test_zone_stock_and_risk_score_exact() -> None:
    assert zone_stock_bp(80000, 40000) == 5000
    assert zone_stock_bp(80000, 0) == 0
    assert zone_stock_bp(30000, 10000) == 3333
    # High rating weight 4 at half fill: 4 * 5000 // 100.
    assert zone_risk_score("high", 80000, 40000) == 200
    assert zone_risk_score("low", 80000, 80000) == 100
    assert zone_risk_score("medium", 80000, 0) == 0
    with pytest.raises(ValidationError):
        zone_stock_bp(0, 0)
    with pytest.raises(ValidationError):
        zone_stock_bp(1000, 1001)
    with pytest.raises(ValidationError):
        zone_risk_score("extreme", 1000, 500)


def test_extinguisher_due_pressure_and_service_date() -> None:
    assert extinguisher_due("2027-01-01", "2027-01-02") == "overdue"
    assert extinguisher_due("2027-01-31", "2027-01-01") == "due_soon"
    assert extinguisher_due("2027-02-01", "2027-01-01") == "ok"
    assert pressure_ok(8000) is True
    assert pressure_ok(7999) is False
    assert next_service_date("foam", "2026-06-01") == "2027-06-01"
    assert next_service_date("co2", "2028-02-29") == "2029-02-28"
    with pytest.raises(ValidationError):
        pressure_ok(10001)
    with pytest.raises(ValidationError):
        next_service_date("halon", "2026-06-01")


def test_alarm_pass_and_hydrant_adequacy() -> None:
    assert alarm_pass_bp(40, 2) == 9500
    assert alarm_pass_bp(3, 1) == 6666
    assert alarm_pass_bp(0, 0) == 0
    assert hydrant_adequate(1000, 15) is True
    assert hydrant_adequate(999, 15) is False
    assert hydrant_adequate(1500, 14) is False
    with pytest.raises(ValidationError):
        alarm_pass_bp(2, 3)


def test_thermal_severity_and_hot_load_bands() -> None:
    assert thermal_severity(700, 700) == "none"
    assert thermal_severity(701, 700) == "watch"
    assert thermal_severity(800, 700) == "urgent"
    assert thermal_severity(1000, 700) == "critical"
    assert hot_load_band(499) == "warm"
    assert hot_load_band(500) == "hot"
    assert hot_load_band(800) == "burning"


def test_watch_checks_and_coverage() -> None:
    assert watch_checks_required(480) == 8
    assert watch_checks_required(481) == 9
    assert watch_checks_required(90, 30) == 3
    assert watch_coverage_bp(6, 8) == 7500
    assert watch_coverage_bp(9, 8) == 10000
    assert watch_coverage_bp(0, 0) == 10000
    with pytest.raises(ValidationError):
        watch_checks_required(0)


def seed_extinguisher(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "EXT-1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "extinguisher",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "kind": "foam",
            "location": "Bale store door",
            "serviced_on": "2026-06-01",
            "next_service_on": "2027-06-01",
        },
    )


def test_alarm_test_failure_restricts_zone_and_clean_test_lifts(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    failed = record_alarm_test(
        store,
        registry,
        code="FAT-1",
        facility_id=ids["facility_id"],
        tested_on="2027-01-05",
        tester="Fire contractor",
        devices_tested=40,
        devices_failed=2,
        zone_id=row_int(zone, "id"),
    )
    assert failed["pass_bp"] == 9500
    assert failed["zone_status"] == "restricted"
    assert get_record(store, registry, "fire-zone", row_int(zone, "id"))["status"] == "restricted"
    clean = record_alarm_test(
        store,
        registry,
        code="FAT-2",
        facility_id=ids["facility_id"],
        tested_on="2027-01-07",
        tester="Fire contractor",
        devices_tested=40,
        devices_failed=0,
        zone_id=row_int(zone, "id"),
    )
    assert clean["pass_bp"] == 10000
    assert clean["zone_status"] == "active"


def test_alarm_test_rejects_other_facility_zone(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South Plant", "city": "Hull"}
    )
    with pytest.raises(ConflictError, match="another facility"):
        record_alarm_test(
            store,
            registry,
            code="FAT-9",
            facility_id=row_int(other, "id"),
            tested_on="2027-01-05",
            tester="Fire contractor",
            devices_tested=10,
            devices_failed=0,
            zone_id=row_int(zone, "id"),
        )


def test_service_extinguisher_rolls_date_and_restores(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    unit = seed_extinguisher(store, registry, ids)
    transition_record(store, registry, "extinguisher", row_int(unit, "id"), "overdue")
    serviced = service_extinguisher(
        store, registry, row_int(unit, "id"), serviced_on="2027-06-03", pressure_bp=9800
    )
    assert serviced["status"] == "in_service"
    assert serviced["serviced_on"] == "2027-06-03"
    assert serviced["next_service_on"] == "2028-06-02"
    assert serviced["pressure_bp"] == 9800
    with pytest.raises(ValidationError, match="below 8000"):
        service_extinguisher(
            store, registry, row_int(unit, "id"), serviced_on="2027-06-04", pressure_bp=7000
        )


def test_sweep_overdue_extinguishers_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    seed_extinguisher(store, registry, ids, "EXT-1")
    late = seed_extinguisher(store, registry, ids, "EXT-2")
    create_record(
        store,
        registry,
        "extinguisher",
        {
            "code": "EXT-3",
            "facility_id": ids["facility_id"],
            "kind": "co2",
            "location": "Office",
            "serviced_on": "2026-01-01",
            "next_service_on": "2027-01-01",
        },
    )
    result = sweep_overdue_extinguishers(store, registry, on_date="2027-02-01")
    assert result == {"on_date": "2027-02-01", "swept": ["EXT-3"], "count": 1}
    again = sweep_overdue_extinguishers(store, registry, on_date="2027-07-01")
    assert again["swept"] == ["EXT-1", "EXT-2"]
    assert get_record(store, registry, "extinguisher", row_int(late, "id"))["status"] == "overdue"


def seed_camera(
    store: Store, registry: SpecRegistry, ids: dict[str, int], zone_id: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "thermal-camera",
        {
            "code": "CAM-1",
            "facility_id": ids["facility_id"],
            "zone_id": zone_id,
            "label": "Bale store north",
            "installed_on": "2026-11-01",
            "threshold_celsius_x10": 700,
        },
    )


def test_thermal_alarm_raise_and_clear_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    camera = seed_camera(store, registry, ids, row_int(zone, "id"))
    with pytest.raises(ValidationError, match="does not exceed"):
        raise_thermal_alarm(
            store,
            registry,
            row_int(camera, "id"),
            code="TA-0",
            raised_on="2027-01-06",
            peak_celsius_x10=700,
        )
    raised = raise_thermal_alarm(
        store,
        registry,
        row_int(camera, "id"),
        code="TA-1",
        raised_on="2027-01-06",
        peak_celsius_x10=850,
    )
    assert raised["excess_celsius_x10"] == 150
    assert raised["severity"] == "urgent"
    alarm = raised["alarm"]
    assert isinstance(alarm, dict)
    cleared = clear_thermal_alarm(
        store,
        registry,
        row_int(alarm, "id"),
        cleared_on="2027-01-06",
        acknowledged_by="Shift lead",
    )
    assert cleared["status"] == "cleared"
    assert cleared["acknowledged_by"] == "Shift lead"
    with pytest.raises(ConflictError, match="is cleared"):
        clear_thermal_alarm(store, registry, row_int(alarm, "id"), cleared_on="2027-01-07")


def test_contain_hot_load_burning_cannot_be_cooled(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    event = create_record(
        store,
        registry,
        "hot-load-event",
        {
            "code": "HOT-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "detected_on": "2027-01-06",
            "temperature_celsius_x10": 850,
            "quantity_kg": 2000,
        },
    )
    with pytest.raises(ConflictError, match="burning"):
        contain_hot_load(store, registry, row_int(event, "id"), action="cooled")
    contained = contain_hot_load(store, registry, row_int(event, "id"), action="quarantined")
    assert contained["band"] == "burning"
    stored = contained["event"]
    assert isinstance(stored, dict)
    assert stored["status"] == "contained"
    assert stored["action"] == "quarantined"


def test_complete_fire_watch_requires_every_check(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    watch = create_record(
        store,
        registry,
        "fire-watch",
        {
            "code": "FW-1",
            "facility_id": ids["facility_id"],
            "zone_id": row_int(zone, "id"),
            "watch_on": "2027-01-06",
            "watcher": "Night guard",
            "start_minute": 1320,
            "duration_minutes": 480,
        },
    )
    with pytest.raises(ConflictError, match="walked 7 of 8"):
        complete_fire_watch(store, registry, row_int(watch, "id"), checks_completed=7)
    completed = complete_fire_watch(store, registry, row_int(watch, "id"), checks_completed=8)
    assert completed["status"] == "completed"
    assert completed["checks_required"] == 8
    assert completed["checks_completed"] == 8


def test_set_zone_stock_ceiling_and_restriction(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    result = set_zone_stock(store, registry, row_int(zone, "id"), current_stock_kg=60000)
    assert result["stock_bp"] == 7500
    assert result["risk_score"] == 300
    with pytest.raises(ConflictError, match="ceiling 80000"):
        set_zone_stock(store, registry, row_int(zone, "id"), current_stock_kg=80001)
    transition_record(store, registry, "fire-zone", row_int(zone, "id"), "restricted")
    with pytest.raises(ConflictError, match="restricted"):
        set_zone_stock(store, registry, row_int(zone, "id"), current_stock_kg=61000)
    lowered = set_zone_stock(store, registry, row_int(zone, "id"), current_stock_kg=50000)
    assert lowered["stock_bp"] == 6250


def seed_report_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Zone, extinguisher, alarm test, hydrant, camera alarm, watch."""
    ids = seed_base(store, registry)
    zone = seed_zone(store, registry, ids)
    seed_extinguisher(store, registry, ids)
    record_alarm_test(
        store,
        registry,
        code="FAT-1",
        facility_id=ids["facility_id"],
        tested_on="2027-01-05",
        tester="Fire contractor",
        devices_tested=40,
        devices_failed=2,
        zone_id=row_int(zone, "id"),
    )
    create_record(
        store,
        registry,
        "hydrant-check",
        {
            "code": "HYD-1",
            "facility_id": ids["facility_id"],
            "location": "Yard hydrant",
            "checked_on": "2027-01-04",
            "checker": "Fire contractor",
            "flow_litres_per_minute": 1200,
            "pressure_bar_x10": 20,
        },
    )
    camera = seed_camera(store, registry, ids, row_int(zone, "id"))
    raise_thermal_alarm(
        store,
        registry,
        row_int(camera, "id"),
        code="TA-1",
        raised_on="2027-01-06",
        peak_celsius_x10=850,
    )
    create_record(
        store,
        registry,
        "hot-load-event",
        {
            "code": "HOT-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "detected_on": "2027-01-06",
            "temperature_celsius_x10": 620,
            "quantity_kg": 3000,
        },
    )
    watch = create_record(
        store,
        registry,
        "fire-watch",
        {
            "code": "FW-1",
            "facility_id": ids["facility_id"],
            "zone_id": row_int(zone, "id"),
            "watch_on": "2027-01-06",
            "watcher": "Night guard",
            "start_minute": 1320,
            "duration_minutes": 480,
        },
    )
    complete_fire_watch(store, registry, row_int(watch, "id"), checks_completed=8)
    return ids


def test_fire_report_exact_aggregates(store: Store, registry: SpecRegistry) -> None:
    seed_report_plant(store, registry)
    report = fire_report(store, registry, on_date="2027-01-08")
    assert report["on_date"] == "2027-01-08"
    assert report["restricted_zones"] == 1
    assert report["overdue_extinguishers"] == 0
    zones = report["zones"]
    assert isinstance(zones, list)
    assert zones[0]["code"] == "ZONE-1"
    assert zones[0]["risk_score"] == 200
    assert zones[0]["headroom_kg"] == 40000
    assert report["alarm_tests"] == [
        {
            "facility_id": 1,
            "tests": 1,
            "devices_tested": 40,
            "devices_failed": 2,
            "pass_bp": 9500,
        }
    ]
    assert report["hydrants"] == [
        {
            "location": "Yard hydrant",
            "facility_id": 1,
            "checked_on": "2027-01-04",
            "flow_litres_per_minute": 1200,
            "pressure_bar_x10": 20,
            "adequate": True,
        }
    ]
    alarms = report["open_thermal_alarms"]
    assert isinstance(alarms, list)
    assert alarms[0]["code"] == "TA-1"
    assert alarms[0]["age_days"] == 2
    assert alarms[0]["severity"] == "urgent"
    assert report["hot_loads"] == [
        {"band": "hot", "action": "cooled", "events": 1, "quantity_kg": 3000, "open": 1}
    ]
    watches = report["fire_watches"]
    assert isinstance(watches, list)
    assert watches[0]["completed"] == 1
    assert watches[0]["coverage_bp"] == 10000


def test_fire_cli_commands_and_permissions() -> None:
    parser = argparse.ArgumentParser(prog="sortmark")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_fire_commands(subparsers)
    assert set(subparsers.choices) == set(FIRE_COMMAND_PERMISSIONS)
    assert FIRE_COMMAND_PERMISSIONS == {
        "record-alarm-test": "fire.write",
        "service-extinguisher": "fire.write",
        "sweep-extinguishers": "fire.write",
        "raise-thermal-alarm": "fire.write",
        "clear-thermal-alarm": "fire.write",
        "contain-hot-load": "fire.write",
        "complete-fire-watch": "fire.write",
        "set-zone-stock": "fire.write",
        "fire-report": "report.view",
    }
