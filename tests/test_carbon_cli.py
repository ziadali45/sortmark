"""Carbon CLI commands end to end, with permission mapping."""

import json
import shlex
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main


def invoke(capsys: pytest.CaptureFixture[str], db: Path, command: str) -> dict[str, object]:
    assert main(["--db", str(db), *shlex.split(command)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_carbon_command_permissions() -> None:
    for command in (
        "record-carbon-activity",
        "close-ghg-inventory",
        "purchase-offset-credit",
        "retire-offsets",
        "void-offset-retirement",
        "record-project-saving",
        "issue-verification",
        "set-carbon-target",
        "close-carbon-target",
    ):
        assert COMMAND_PERMISSIONS[command] == "carbon.write"
    assert COMMAND_PERMISSIONS["carbon-report"] == "report.view"


def test_carbon_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    facility = invoke(capsys, db, "facility add --code MRF1 --name 'North Plant' --city Leeds")
    assert facility["id"] == 1
    factor = invoke(
        capsys,
        db,
        "emission-factor add --code DIESEL --label 'Diesel factor' --scope scope1 "
        "--category diesel --unit litre --factor-milli-kg-per-unit 2680 "
        "--valid-from 2026-01-01 --source 'published table'",
    )
    assert factor["status"] == "draft"
    factor = invoke(capsys, db, "emission-factor transition 1 active")
    assert factor["status"] == "active"
    inventory = invoke(
        capsys,
        db,
        "ghg-inventory add --code INV2026 --facility-id 1 "
        "--label '2026 inventory' --period-start 2026-01-01",
    )
    assert inventory["status"] == "draft"
    invoke(capsys, db, "ghg-inventory transition 1 open")
    activity = invoke(
        capsys,
        db,
        "record-carbon-activity --code ACT1 --facility-id 1 --factor-id 1 "
        "--activity-on 2026-02-10 --quantity-milliunits 12500000 --inventory-id 1",
    )
    assert activity["kg_co2e"] == 33500
    assert activity["scope"] == "scope1"
    closed = invoke(capsys, db, "close-ghg-inventory --inventory-id 1")
    assert closed["total_kg"] == 33500
    assert closed["scope1_share_bp"] == 10000
    credit = invoke(
        capsys,
        db,
        "purchase-offset-credit --code OFF1 --facility-id 1 "
        "--label 'Woodland credits' --registry-name 'Registry A' "
        "--vintage-year 2025 --quantity-kg 100000 "
        "--price-cents-per-tonne 2500 --purchased-on 2026-02-01",
    )
    assert credit["total_cost_cents"] == 250000
    retired = invoke(
        capsys,
        db,
        "retire-offsets --credit-id 1 --code RET1 --retired-on 2026-03-01 "
        "--quantity-kg 33500 --beneficiary 'North Plant' "
        "--reason '2026 inventory' --inventory-id 1",
    )
    assert retired["balance_kg"] == 66500
    assert retired["retirement_share_bp"] == 3350
    report = invoke(capsys, db, "carbon-report --facility-id 1")
    assert report["gross_kg"] == 33500
    assert report["net_kg"] == 0
    target = invoke(
        capsys,
        db,
        "set-carbon-target --code TGT2030 --facility-id 1 "
        "--label '42 percent cut' --base-year 2025 --base-kg 1000000 "
        "--target-year 2030 --reduction-bp 4200",
    )
    assert target["target_kg"] == 580000
    closed_target = invoke(capsys, db, "close-carbon-target --target-id 1 --current-kg 580000")
    assert closed_target["outcome"] == "met"
    assert closed_target["progress_bp"] == 10000


def test_carbon_cli_error_is_json_exit_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    code = main(["--db", str(db), "close-ghg-inventory", "--inventory-id", "99"])
    assert code == 1
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["error"] == "not_found"
