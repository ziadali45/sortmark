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
