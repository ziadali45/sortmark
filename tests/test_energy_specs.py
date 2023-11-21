import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_energy import ENERGY_COMMAND_PERMISSIONS, add_energy_commands
from sortmark.domain_energy import ENERGY_SPECS, register_energy
from sortmark.energy import (
    activate_tariff,
    reconcile_bill,
    record_reading,
    verify_reading,
)
from sortmark.energy_reports import (
    AllocationShare,
    allocate_bill,
    allocation_by_cost_centre,
    approve_bill,
    bill_status_totals,
    carbon_by_facility,
    certificate_coverage_by_facility,
    consumption_by_utility,
    demand_peaks_by_meter,
    energy_cost_per_tonne,
    evaluate_energy_target,
    meter_status_totals,
    pay_bill,
    post_carbon_entry,
    reading_quality_by_meter,
    record_demand_event,
    retire_certificate,
    target_outcomes,
    unpaid_bills,
)
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_energy import ENERGY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    # Local registration, guarded so the suite still passes once
    # the energy specs are wired into build_registry centrally.
    reg = build_registry()
    if "energy-meter" not in reg.names():
        register_energy(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "energy.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    return row_int(facility, "id")


def seed_meter(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "MTR1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "energy-meter",
        {
            "code": code,
            "facility_id": facility_id,
            "utility": "electricity",
            "name": "Main incomer",
            "serial_ref": "SN-100",
            "rollover_modulus_kwh": 100000,
            "multiplier": 1,
            "contracted_kw": 400,
            "installed_on": "2026-12-01",
        },
    )


def seed_tariff(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "TAR1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "utility-tariff",
        {
            "code": code,
            "facility_id": facility_id,
            "utility": "electricity",
            "name": "Grid 2027",
            "starts_on": "2027-01-01",
            "ends_on": "2027-12-31",
            "band1_limit_kwh": 1000,
            "band1_millicents_per_kwh": 24375,
            "band2_millicents_per_kwh": 18750,
            "standing_charge_cents_per_day": 450,
            "demand_cents_per_kw": 1200,
            "excess_demand_bp": 15000,
            "tax_bp": 500,
        },
    )


def seed_bill(
    store: Store,
    registry: SpecRegistry,
    meter_id: int,
    tariff_id: int,
    code: str = "BILL1",
    billed_cents: int = 670000,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "utility-bill",
        {
            "code": code,
            "meter_id": meter_id,
            "tariff_id": tariff_id,
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "due_on": "2027-02-14",
            "billed_kwh": 1520,
            "billed_cents": billed_cents,
            "peak_kw": 460,
        },
    )


def test_energy_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in ENERGY_SPECS]
    assert names == [
        "energy-meter",
        "meter-reading",
        "utility-tariff",
        "utility-bill",
        "energy-allocation",
        "demand-event",
        "renewable-certificate",
        "carbon-entry",
        "energy-target",
    ]
    for name in names:
        assert registry.names().count(name) == 1
    with pytest.raises(ValueError, match="duplicate entity spec energy-meter"):
        register_energy(registry)


def test_energy_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in ENERGY_MIGRATIONS] == [33, 34, 35]
    applied = store.applied_migrations()
    for version in (33, 34, 35):
        assert applied.count(version) == 1
    assert store.migrate(ENERGY_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "energy_meters",
        "meter_readings",
        "utility_tariffs",
        "utility_bills",
        "energy_allocations",
        "demand_events",
        "renewable_certificates",
        "carbon_entries",
        "energy_targets",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_meter_defaults_transitions_and_validation(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    assert meter["status"] == "active"
    assert meter["contracted_kw"] == 400
    assert get_by_code(store, registry, "energy-meter", "mtr1")["id"] == meter["id"]
    faulty = transition_record(store, registry, "energy-meter", row_int(meter, "id"), "faulty")
    assert faulty["status"] == "faulty"
    back = transition_record(store, registry, "energy-meter", row_int(meter, "id"), "active")
    assert back["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "energy-meter", row_int(meter, "id"), "active")
    with pytest.raises(TransitionError):
        update_record(store, registry, "energy-meter", row_int(meter, "id"), {"status": "retired"})
    with pytest.raises(ConflictError):
        seed_meter(store, registry, facility_id)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "energy-meter",
            {
                "code": "MTR2",
                "facility_id": facility_id,
                "utility": "steam",
                "name": "Bad",
                "installed_on": "2027-01-01",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "energy-meter",
            {"code": "MTR3", "facility_id": 9999, "name": "Orphan", "installed_on": "2027-01-01"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "energy-meter",
            {
                "code": "MTR4",
                "facility_id": facility_id,
                "name": "Zero multiplier",
                "multiplier": 0,
                "installed_on": "2027-01-01",
            },
        )


def test_reading_and_tariff_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    reading = create_record(
        store,
        registry,
        "meter-reading",
        {
            "code": "RD1",
            "meter_id": row_int(meter, "id"),
            "read_on": "2027-01-31",
            "register_kwh": 1400,
            "previous_register_kwh": 99900,
            "consumption_kwh": 1500,
        },
    )
    assert reading["status"] == "recorded"
    assert reading["kind"] == "actual"
    verified = transition_record(
        store, registry, "meter-reading", row_int(reading, "id"), "verified"
    )
    assert verified["status"] == "verified"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "meter-reading", row_int(reading, "id"), "recorded")
    tariff = seed_tariff(store, registry, facility_id)
    assert tariff["status"] == "draft"
    assert tariff["excess_demand_bp"] == 15000
    assert tariff["tax_bp"] == 500
    active = transition_record(store, registry, "utility-tariff", row_int(tariff, "id"), "active")
    assert active["status"] == "active"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "utility-tariff",
            {
                "code": "TAR2",
                "facility_id": facility_id,
                "name": "Bad tax",
                "starts_on": "2027-01-01",
                "ends_on": "2027-12-31",
                "tax_bp": 10001,
            },
        )


def test_bill_spec_lifecycle(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    assert bill["status"] == "received"
    assert bill["metered_kwh"] == 0
    assert bill["variance_cents"] == 0
    for target in ("disputed", "reconciled", "approved", "paid"):
        bill = transition_record(store, registry, "utility-bill", row_int(bill, "id"), target)
        assert bill["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "utility-bill", row_int(bill, "id"), "approved")
    bills = list_records(store, registry, "utility-bill", filters={"status": "paid"})
    assert [row["code"] for row in bills] == ["BILL1"]
    with pytest.raises(ValidationError):
        seed_bill(
            store,
            registry,
            row_int(meter, "id"),
            row_int(tariff, "id"),
            code="BILL2",
            billed_cents=-1,
        )


def test_allocation_and_demand_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    line = create_record(
        store,
        registry,
        "line",
        {
            "code": "LINE1",
            "facility_id": facility_id,
            "name": "Optical sort",
            "capacity_kg_per_hour": 5000,
        },
    )
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    allocation = create_record(
        store,
        registry,
        "energy-allocation",
        {
            "code": "AL1",
            "bill_id": row_int(bill, "id"),
            "line_id": row_int(line, "id"),
            "cost_centre": "sorting",
            "weight": 3,
            "share_bp": 5000,
            "allocated_kwh": 750,
            "allocated_cents": 335000,
        },
    )
    assert allocation["status"] == "draft"
    posted = transition_record(
        store, registry, "energy-allocation", row_int(allocation, "id"), "posted"
    )
    assert posted["status"] == "posted"
    unlinked = create_record(
        store,
        registry,
        "energy-allocation",
        {"code": "AL2", "bill_id": row_int(bill, "id"), "cost_centre": "baling", "weight": 2},
    )
    assert unlinked["line_id"] is None
    event = create_record(
        store,
        registry,
        "demand-event",
        {
            "code": "DE1",
            "meter_id": row_int(meter, "id"),
            "occurred_on": "2027-01-15",
            "peak_kw": 460,
            "contracted_kw": 400,
            "excess_kw": 60,
            "duration_minutes": 30,
            "charge_cents": 108000,
        },
    )
    assert event["status"] == "recorded"
    waived = transition_record(store, registry, "demand-event", row_int(event, "id"), "waived")
    assert waived["status"] == "waived"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "demand-event", row_int(event, "id"), "verified")


def test_certificate_and_carbon_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    cert = create_record(
        store,
        registry,
        "renewable-certificate",
        {
            "code": "CERT1",
            "facility_id": facility_id,
            "scheme": "guarantee_of_origin",
            "vintage_year": 2026,
            "quantity_kwh": 2000,
            "issued_on": "2027-01-05",
            "expires_on": "2027-12-31",
        },
    )
    assert cert["status"] == "held"
    assert cert["retired_kwh"] == 0
    assert cert["retired_on"] == ""
    retired = transition_record(
        store, registry, "renewable-certificate", row_int(cert, "id"), "retired"
    )
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "renewable-certificate", row_int(cert, "id"), "held")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "renewable-certificate",
            {
                "code": "CERT2",
                "facility_id": facility_id,
                "scheme": "carbon_credit",
                "quantity_kwh": 100,
                "issued_on": "2027-01-05",
                "expires_on": "2027-12-31",
            },
        )
    entry = create_record(
        store,
        registry,
        "carbon-entry",
        {
            "code": "CO1",
            "facility_id": facility_id,
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "energy_kwh": 1500,
            "processed_kg": 250000,
            "emission_factor_g_per_kwh": 207,
            "co2_grams": 310500,
            "intensity_g_per_tonne": 1242,
        },
    )
    assert entry["status"] == "draft"
    posted = transition_record(store, registry, "carbon-entry", row_int(entry, "id"), "posted")
    assert posted["status"] == "posted"
    entries = list_records(store, registry, "carbon-entry", filters={"facility_id": facility_id})
    assert [row["code"] for row in entries] == ["CO1"]


def seed_report_scenario(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """January reconciled/allocated/paid, with demand, cert, carbon."""
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    activate_tariff(store, registry, row_int(tariff, "id"))
    baseline = record_reading(
        store,
        registry,
        code="RD0",
        meter_id=row_int(meter, "id"),
        read_on="2027-01-01",
        register_kwh=99900,
    )
    january = record_reading(
        store,
        registry,
        code="RD1",
        meter_id=row_int(meter, "id"),
        read_on="2027-01-31",
        register_kwh=1400,
        kind="estimated",
    )
    verify_reading(store, registry, row_int(baseline, "id"))
    verify_reading(store, registry, row_int(january, "id"))
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    reconcile_bill(store, registry, row_int(bill, "id"))
    allocate_bill(
        store,
        registry,
        row_int(bill, "id"),
        (
            AllocationShare(code="AL1", cost_centre="sorting", weight=3),
            AllocationShare(code="AL2", cost_centre="baling", weight=2),
            AllocationShare(code="AL3", cost_centre="yard", weight=1),
        ),
    )
    approve_bill(store, registry, row_int(bill, "id"))
    record_demand_event(
        store,
        registry,
        code="DE1",
        meter_id=row_int(meter, "id"),
        occurred_on="2027-01-15",
        peak_kw=460,
        duration_minutes=30,
        demand_cents_per_kw=1200,
    )
    cert = create_record(
        store,
        registry,
        "renewable-certificate",
        {
            "code": "CERT1",
            "facility_id": facility_id,
            "quantity_kwh": 2000,
            "issued_on": "2027-01-05",
            "expires_on": "2027-12-31",
        },
    )
    retire_certificate(store, registry, row_int(cert, "id"), kwh=1500, retired_on="2027-02-01")
    post_carbon_entry(
        store,
        registry,
        code="CO1",
        facility_id=facility_id,
        period_start="2027-01-01",
        period_end="2027-01-31",
        energy_kwh=1500,
        processed_kg=250000,
        emission_factor_g_per_kwh=207,
    )
    target = create_record(
        store,
        registry,
        "energy-target",
        {
            "code": "TGT1",
            "facility_id": facility_id,
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "target_kwh": 1600,
        },
    )
    evaluate_energy_target(store, registry, row_int(target, "id"))
    return {
        "facility_id": facility_id,
        "meter_id": row_int(meter, "id"),
        "bill_id": row_int(bill, "id"),
    }


def test_energy_reports_exact_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_report_scenario(store, registry)
    consumption = consumption_by_utility(store, month="2027-01")
    assert consumption == [
        {
            "facility_id": ids["facility_id"],
            "utility": "electricity",
            "readings": 2,
            "consumption_kwh": 1500,
            "estimated_kwh": 1500,
        }
    ]
    assert consumption_by_utility(store, month="2027-02") == []
    with pytest.raises(ValidationError):
        consumption_by_utility(store, month="2027-13")
    assert bill_status_totals(store) == [
        {
            "status": "approved",
            "bills": 1,
            "billed_kwh": 1520,
            "metered_kwh": 1500,
            "billed_cents": 670000,
            "expected_cents": 667485,
            "variance_cents": 2515,
        }
    ]
    unpaid = unpaid_bills(store, on_date="2027-02-14")
    assert [row["code"] for row in unpaid] == ["BILL1"]
    assert unpaid[0]["billed_cents"] == 670000
    assert unpaid_bills(store, on_date="2027-02-13") == []
    centres = allocation_by_cost_centre(store)
    assert [(row["cost_centre"], row["allocated_cents"]) for row in centres] == [
        ("sorting", 335000),
        ("baling", 223333),
        ("yard", 111667),
    ]
    peaks = demand_peaks_by_meter(store)
    assert peaks[0]["peak_kw"] == 460
    assert peaks[0]["excess_kw"] == 60
    assert peaks[0]["charge_cents"] == 108000


def test_energy_reports_coverage_carbon_cost(store: Store, registry: SpecRegistry) -> None:
    ids = seed_report_scenario(store, registry)
    coverage = certificate_coverage_by_facility(store)
    assert coverage == [
        {
            "facility_id": ids["facility_id"],
            "facility_code": "MRF1",
            "held_kwh": 500,
            "retired_kwh": 1500,
            "expired": 0,
            "cancelled": 0,
            "consumption_kwh": 1500,
            "coverage_bp": 10000,
        }
    ]
    carbon = carbon_by_facility(store)
    assert carbon == [
        {
            "facility_id": ids["facility_id"],
            "entries": 1,
            "energy_kwh": 1500,
            "processed_kg": 250000,
            "co2_grams": 310500,
            "co2_kg": 311,
            "intensity_g_per_tonne": 1242,
        }
    ]
    assert meter_status_totals(store) == [
        {"utility": "electricity", "status": "active", "meters": 1}
    ]
    quality = reading_quality_by_meter(store)
    assert quality[0]["readings"] == 2
    assert quality[0]["estimated_kwh"] == 1500
    assert quality[0]["estimated_bp"] == 10000
    assert target_outcomes(store) == [
        {
            "status": "met",
            "targets": 1,
            "target_kwh": 1600,
            "actual_kwh": 1500,
            "variance_kwh": -100,
        }
    ]
    # Nothing paid yet, so cost per tonne is zero until payment.
    assert energy_cost_per_tonne(store, processed_kg=250000) == {
        "paid_cents": 0,
        "metered_kwh": 0,
        "processed_kg": 250000,
        "cost_cents_per_tonne": 0,
    }
    pay_bill(store, registry, ids["bill_id"])
    assert energy_cost_per_tonne(store, processed_kg=250000) == {
        "paid_cents": 670000,
        "metered_kwh": 1500,
        "processed_kg": 250000,
        "cost_cents_per_tonne": 2680,
    }


def run_energy_cli(store: Store, registry: SpecRegistry, argv: list[str]) -> object:
    parser = argparse.ArgumentParser(prog="sortmark")
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_energy_commands(subparsers)
    args = parser.parse_args(argv)
    return args.handler(store, registry, args)


def test_energy_cli_commands_and_permissions(store: Store, registry: SpecRegistry) -> None:
    assert ENERGY_COMMAND_PERMISSIONS["record-meter-reading"] == "energy.write"
    assert ENERGY_COMMAND_PERMISSIONS["allocate-bill"] == "energy.write"
    assert ENERGY_COMMAND_PERMISSIONS["evaluate-energy-target"] == "energy.write"
    assert ENERGY_COMMAND_PERMISSIONS["energy-report"] == "report.view"
    assert len(ENERGY_COMMAND_PERMISSIONS) == 17
    assert ENERGY_COMMAND_PERMISSIONS["bill-variance"] == "report.view"
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    activated = run_energy_cli(
        store, registry, ["activate-tariff", "--tariff-id", str(tariff["id"])]
    )
    assert isinstance(activated, dict)
    assert activated["status"] == "active"
    baseline = run_energy_cli(
        store,
        registry,
        [
            "record-meter-reading",
            "--code",
            "RD0",
            "--meter-id",
            str(meter["id"]),
            "--read-on",
            "2027-01-01",
            "--register-kwh",
            "99900",
        ],
    )
    january = run_energy_cli(
        store,
        registry,
        [
            "record-meter-reading",
            "--code",
            "RD1",
            "--meter-id",
            str(meter["id"]),
            "--read-on",
            "2027-01-31",
            "--register-kwh",
            "1400",
        ],
    )
    assert isinstance(baseline, dict) and isinstance(january, dict)
    assert january["consumption_kwh"] == 1500
    for reading in (baseline, january):
        verified = run_energy_cli(
            store, registry, ["verify-meter-reading", "--reading-id", str(reading["id"])]
        )
        assert isinstance(verified, dict)
        assert verified["status"] == "verified"
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    reconciled = run_energy_cli(store, registry, ["reconcile-bill", "--bill-id", str(bill["id"])])
    assert isinstance(reconciled, dict)
    assert reconciled["status"] == "reconciled"
    assert reconciled["expected_cents"] == 667485
    allocated = run_energy_cli(
        store,
        registry,
        [
            "allocate-bill",
            "--bill-id",
            str(bill["id"]),
            "--share",
            "AL1:sorting:3",
            "--share",
            "AL2:baling:2",
            "--share",
            "AL3:yard:1",
        ],
    )
    assert isinstance(allocated, dict)
    allocations = allocated["allocations"]
    assert isinstance(allocations, list)
    assert [row["allocated_cents"] for row in allocations] == [335000, 223333, 111667]
    with pytest.raises(ValidationError):
        run_energy_cli(
            store,
            registry,
            ["allocate-bill", "--bill-id", str(bill["id"]), "--share", "AL9:sorting"],
        )
    report = run_energy_cli(
        store,
        registry,
        ["energy-report", "--on", "2027-02-14", "--month", "2027-01", "--processed-kg", "250000"],
    )
    assert isinstance(report, dict)
    assert report["consumption_by_utility"][0]["consumption_kwh"] == 1500
    assert report["allocation_by_cost_centre"][0]["cost_centre"] == "sorting"
    assert report["reading_quality"][0]["estimated_bp"] == 0
    variance = run_energy_cli(store, registry, ["bill-variance", "--bill-id", str(bill["id"])])
    assert isinstance(variance, dict)
    assert variance["variance_cents"] == 2515
    assert variance["variance_bp"] == 38
