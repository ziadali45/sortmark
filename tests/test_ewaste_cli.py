"""E-waste CLI: gated operations and the combined report."""

import json
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main
from sortmark.cli_ewaste import EWASTE_COMMAND_PERMISSIONS
from sortmark.domain_people import PERMISSIONS


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_ewaste_command_permissions() -> None:
    assert len(EWASTE_COMMAND_PERMISSIONS) == 9
    assert EWASTE_COMMAND_PERMISSIONS["accept-device-intake"] == "ewaste.write"
    assert EWASTE_COMMAND_PERMISSIONS["issue-data-destruction-cert"] == "ewaste.write"
    assert EWASTE_COMMAND_PERMISSIONS["ewaste-report"] == "report.view"
    assert "ewaste.write" in PERMISSIONS
    assert PERMISSIONS.count("ewaste.write") == 1
    for name, permission in EWASTE_COMMAND_PERMISSIONS.items():
        assert COMMAND_PERMISSIONS[name] == permission


def seed_cli_plant(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    init = invoke(capsys, db, "init")
    migrations = init["migrations"]
    assert isinstance(migrations, list)
    assert {93, 94, 95}.issubset(set(migrations))
    facility = invoke(
        capsys,
        db,
        "facility",
        "add",
        "--code",
        "MRF1",
        "--name",
        "North Plant",
        "--city",
        "Leeds",
    )
    assert facility["id"] == 1
    intake = invoke(
        capsys,
        db,
        "device-intake",
        "add",
        "--code",
        "IN-1",
        "--facility-id",
        "1",
        "--label",
        "Server refresh",
        "--category",
        "server",
        "--received-on",
        "2026-03-02",
        "--units",
        "40",
        "--gross-grams",
        "800000",
        "--data-bearing-units",
        "40",
        "--battery-units",
        "8",
        "--hazardous-bp",
        "400",
        "--contamination-bp",
        "200",
    )
    assert intake["id"] == 1
    assert intake["status"] == "received"
    batch = invoke(
        capsys,
        db,
        "dismantle-batch",
        "add",
        "--code",
        "DB-1",
        "--facility-id",
        "1",
        "--device-intake-id",
        "1",
        "--label",
        "March servers",
        "--started-on",
        "2026-03-03",
        "--operator",
        "Jo",
        "--input-grams",
        "800000",
    )
    assert batch["id"] == 1
    assert batch["status"] == "planned"


def test_cli_gate_dismantle_and_lots(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = tmp_path / "ewaste.db"
    seed_cli_plant(capsys, db)
    gated = invoke(capsys, db, "accept-device-intake", "--intake-id", "1")
    assert gated["verdict"] == "accept"
    assert gated["expected_recovered_grams"] == 672000
    assert gated["total_cents"] == 120960
    completed = invoke(
        capsys,
        db,
        "complete-dismantle-batch",
        "--batch-id",
        "1",
        "--recovered-grams",
        "672000",
        "--residue-grams",
        "90000",
        "--hazardous-grams",
        "20000",
        "--units-processed",
        "40",
    )
    assert completed["yield_bp"] == 8400
    assert completed["loss_grams"] == 18000
    board = invoke(
        capsys,
        db,
        "book-circuit-board-lot",
        "--code",
        "CB-1",
        "--facility-id",
        "1",
        "--label",
        "Server boards",
        "--grade",
        "server",
        "--grams",
        "12000",
        "--contamination-bp",
        "300",
        "--dismantle-batch-id",
        "1",
    )
    assert board["total_cents"] == 16878
    battery = invoke(
        capsys,
        db,
        "battery-lot",
        "add",
        "--code",
        "BAT-1",
        "--facility-id",
        "1",
        "--label",
        "Laptop packs",
        "--chemistry",
        "lithium_ion",
        "--units",
        "100",
        "--grams",
        "45000",
        "--damaged-units",
        "10",
        "--state-of-charge-bp",
        "5000",
    )
    assert battery["id"] == 1
    classified = invoke(capsys, db, "classify-battery-lot", "--lot-id", "1")
    assert classified["hazard_class"] == "high"
    assert classified["disposal_fee_cents"] == 14400
    cable = invoke(
        capsys,
        db,
        "book-cable-lot",
        "--code",
        "CAB-1",
        "--facility-id",
        "1",
        "--label",
        "Power leads",
        "--cable-type",
        "copper",
        "--grams",
        "30000",
        "--copper-bp",
        "5500",
        "--insulation-bp",
        "3500",
    )
    assert cable["total_cents"] == 10230
    assert cable["price_cents_per_kg"] == 341


def test_cli_manifest_dispatch_cert_and_report(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = tmp_path / "ewaste.db"
    seed_cli_plant(capsys, db)
    invoke(capsys, db, "accept-device-intake", "--intake-id", "1")
    component = invoke(
        capsys,
        db,
        "hazardous-component",
        "add",
        "--code",
        "HAZ-1",
        "--facility-id",
        "1",
        "--label",
        "CRT tubes",
        "--kind",
        "crt",
        "--units",
        "12",
        "--grams",
        "90000",
    )
    assert component["id"] == 1
    manifested = invoke(capsys, db, "manifest-hazardous-component", "--component-id", "1")
    assert manifested["total_cents"] == 18900
    shipment = invoke(
        capsys,
        db,
        "ewaste-shipment",
        "add",
        "--code",
        "EW-SH-1",
        "--facility-id",
        "1",
        "--label",
        "Boards to smelter",
        "--destination",
        "Antwerp",
        "--shipped-on",
        "2026-03-10",
        "--grams",
        "12000",
        "--value-cents",
        "17000",
        "--freight-cents",
        "2000",
        "--handling-bp",
        "250",
    )
    assert shipment["id"] == 1
    dispatched = invoke(capsys, db, "dispatch-ewaste-shipment", "--shipment-id", "1")
    assert dispatched["net_cents"] == 14575
    cert = invoke(
        capsys,
        db,
        "data-destruction-cert",
        "add",
        "--code",
        "CERT-1",
        "--facility-id",
        "1",
        "--device-intake-id",
        "1",
        "--label",
        "Server drives",
        "--method",
        "shred",
        "--units",
        "40",
        "--destroyed-on",
        "2026-03-04",
    )
    assert cert["id"] == 1
    issued = invoke(capsys, db, "issue-data-destruction-cert", "--cert-id", "1")
    assert issued["total_cents"] == 18000
    report = invoke(capsys, db, "ewaste-report", "--on", "2026-03-12")
    assert report["intake_grams"] == 800000
    assert report["open_intake_count"] == 0
    destruction = report["destruction"]
    assert isinstance(destruction, dict)
    assert destruction["units"] == 40
    shown = invoke(capsys, db, "device-intake", "show", "1")
    assert shown["status"] == "accepted"
    assert shown["total_cents"] == 120960
