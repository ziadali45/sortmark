"""Organics CLI: gated operations and the combined report."""

import json
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main
from sortmark.cli_organics import ORGANICS_COMMAND_PERMISSIONS


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_organics_command_permissions() -> None:
    assert len(ORGANICS_COMMAND_PERMISSIONS) == 15
    assert ORGANICS_COMMAND_PERMISSIONS["accept-feedstock"] == "organics.write"
    assert ORGANICS_COMMAND_PERMISSIONS["book-compost-dispatch"] == "organics.write"
    assert ORGANICS_COMMAND_PERMISSIONS["organics-report"] == "report.view"
    for name, permission in ORGANICS_COMMAND_PERMISSIONS.items():
        assert COMMAND_PERMISSIONS[name] == permission


def test_organics_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "organics.db"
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
    batch = invoke(
        capsys,
        db,
        "feedstock-batch",
        "add",
        "--code",
        "FB-1",
        "--facility-id",
        "1",
        "--label",
        "Canteen food waste",
        "--kind",
        "food_waste",
        "--received-on",
        "2026-03-02",
        "--wet-kg",
        "12000",
        "--moisture-bp",
        "7200",
        "--carbon-bp",
        "4200",
        "--nitrogen-bp",
        "210",
        "--contamination-bp",
        "120",
    )
    assert batch["status"] == "received"
    accepted = invoke(capsys, db, "accept-feedstock", "--batch-id", "1")
    assert accepted["verdict"] == "accept"
    assert accepted["dry_matter_kg"] == 3360
    formed = invoke(
        capsys,
        db,
        "form-windrow",
        "--code",
        "W-1",
        "--facility-id",
        "1",
        "--label",
        "Pad A row 1",
        "--formed-on",
        "2026-03-03",
        "--batch-id",
        "1",
        "--length-m",
        "60",
    )
    assert formed["initial_kg"] == 12000
    assert formed["blend_moisture_bp"] == 7200
    assert formed["moisture_verdict"] == "saturated"
    activated = invoke(capsys, db, "activate-windrow", "--windrow-id", "1")
    assert activated["status"] == "active"
    turning = invoke(
        capsys,
        db,
        "record-turning",
        "--windrow-id",
        "1",
        "--code",
        "T-1",
        "--turned-on",
        "2026-03-06",
        "--operator",
        "Jo",
        "--temp-before-c-x10",
        "620",
        "--temp-after-c-x10",
        "540",
        "--moisture-bp",
        "5600",
    )
    assert turning["temperature_verdict"] == "sanitising"
    assert turning["compliant"] is True
    report = invoke(capsys, db, "organics-report", "--on", "2026-03-31")
    assert report["live_windrows"] == 1
    assert report["windrow_kg"] == 12000
    turning_summary = report["turning"]
    assert isinstance(turning_summary, dict)
    assert turning_summary["compliance_bp"] == 10000
