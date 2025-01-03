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
