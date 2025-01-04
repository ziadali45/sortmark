"""Metals CLI: gated operations and the combined report."""

import json
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main
from sortmark.cli_metals import METALS_COMMAND_PERMISSIONS
from sortmark.domain_people import PERMISSIONS


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_metals_command_permissions() -> None:
    assert len(METALS_COMMAND_PERMISSIONS) == 9
    assert METALS_COMMAND_PERMISSIONS["accept-metal-lot"] == "metals.write"
    assert METALS_COMMAND_PERMISSIONS["bale-metal"] == "metals.write"
    assert METALS_COMMAND_PERMISSIONS["metals-report"] == "report.view"
    assert "metals.write" in PERMISSIONS
    assert PERMISSIONS.count("metals.write") == 1
    for name, permission in METALS_COMMAND_PERMISSIONS.items():
        assert COMMAND_PERMISSIONS[name] == permission


def seed_cli_plant(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    init = invoke(capsys, db, "init")
    assert init == {"migrations": [*range(1, 78), 84, 85, 86]}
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
    source = invoke(
        capsys,
        db,
        "metal-source",
        "add",
        "--code",
        "SRC-1",
        "--facility-id",
        "1",
        "--label",
        "Demolition contractor",
        "--kind",
        "demolition",
        "--contracted-kg-per-month",
        "120000",
        "--expected-ferrous-bp",
        "6200",
    )
    assert source["status"] == "active"
    lot = invoke(
        capsys,
        db,
        "metal-lot",
        "add",
        "--code",
        "LOT-1",
        "--facility-id",
        "1",
        "--metal-source-id",
        "1",
        "--label",
        "Structural steel",
        "--metal-type",
        "steel",
        "--received-on",
        "2026-03-02",
        "--gross-kg",
        "10000",
        "--moisture-bp",
        "400",
        "--contamination-bp",
        "200",
        "--ferrous-bp",
        "6200",
        "--price-cents-per-kg",
        "20",
    )
    assert lot["status"] == "received"


def test_metals_cli_separation_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "metals.db"
    seed_cli_plant(capsys, db)
    accepted = invoke(capsys, db, "accept-metal-lot", "--lot-id", "1")
    assert accepted["verdict"] == "accept"
    assert accepted["payable_kg"] == 9400
    assert accepted["total_cents"] == 188000
    magnet = invoke(
        capsys,
        db,
        "record-magnet-run",
        "--lot-id",
        "1",
        "--code",
        "MAG-1",
        "--run-on",
        "2026-03-03",
        "--operator",
        "Jo",
        "--input-kg",
        "10000",
        "--ferrous-kg",
        "5700",
        "--nonferrous-kg",
        "3800",
        "--reject-kg",
        "300",
        "--magnet-strength-mt",
        "120",
    )
    assert magnet["recovery_bp"] == 9193
    assert magnet["loss_kg"] == 200
    eddy = invoke(
        capsys,
        db,
        "record-eddy-run",
        "--lot-id",
        "1",
        "--code",
        "EDDY-1",
        "--run-on",
        "2026-03-03",
        "--operator",
        "Jo",
        "--input-kg",
        "3800",
        "--recovered-kg",
        "3200",
        "--residue-kg",
        "400",
        "--reject-kg",
        "100",
        "--rotor-hz",
        "50",
    )
    assert eddy["recovery_bp"] == 8421
    assert eddy["residue_bp"] == 1052


def test_metals_cli_trading_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "metals.db"
    seed_cli_plant(capsys, db)
    invoke(capsys, db, "accept-metal-lot", "--lot-id", "1")
    grade = invoke(
        capsys,
        db,
        "metal-grade",
        "add",
        "--code",
        "GR-CU-WIRE",
        "--facility-id",
        "1",
        "--label",
        "Copper wire",
        "--metal-type",
        "copper",
        "--grade",
        "wire",
    )
    assert grade["status"] == "draft"
    activated = invoke(capsys, db, "activate-metal-grade", "--grade-id", "1")
    assert activated["price_cents_per_kg"] == 775
    order = invoke(
        capsys,
        db,
        "shear-order",
        "add",
        "--code",
        "SH-1",
        "--facility-id",
        "1",
        "--label",
        "Shear beams",
        "--ordered-on",
        "2026-03-04",
        "--due-on",
        "2026-03-06",
        "--input-kg",
        "10000",
    )
    assert order["status"] == "planned"
    completed = invoke(
        capsys,
        db,
        "complete-shear-order",
        "--order-id",
        "1",
        "--output-kg",
        "8500",
        "--scrap-kg",
        "1200",
    )
    assert completed["yield_bp"] == 8500
    assert completed["loss_kg"] == 300
    bale = invoke(
        capsys,
        db,
        "bale-metal",
        "--code",
        "MB-1",
        "--facility-id",
        "1",
        "--label",
        "Copper bale",
        "--metal-type",
        "copper",
        "--baled-on",
        "2026-03-05",
        "--kg",
        "800",
        "--length-mm",
        "1200",
        "--width-mm",
        "800",
        "--height-mm",
        "800",
        "--metal-grade-id",
        "1",
    )
    assert bale["density_kg_per_m3"] == 1042
    assert bale["density_verdict"] == "dense"
    advanced = invoke(capsys, db, "advance-metal-bale", "--bale-id", "1", "--to-status", "reserved")
    assert advanced["from_status"] == "stored"
    target = invoke(
        capsys,
        db,
        "metal-target",
        "add",
        "--code",
        "MT-2026-03",
        "--facility-id",
        "1",
        "--label",
        "March steel",
        "--metal-type",
        "steel",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--target-kg",
        "10000",
    )
    assert target["status"] == "open"
    closed = invoke(capsys, db, "close-metal-target", "--target-id", "1", "--actual-kg", "8500")
    assert closed["verdict"] == "missed"
    assert closed["attainment_bp"] == 8500
    report = invoke(capsys, db, "metals-report", "--on", "2026-03-16")
    assert report["lot_kg"] == 10000
    assert report["bale_kg"] == 800
    assert report["open_targets"] == 0


def test_metals_cli_error_is_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "metals.db"
    seed_cli_plant(capsys, db)
    code = main(["--db", str(db), "accept-metal-lot", "--lot-id", "999"])
    assert code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "not_found"
