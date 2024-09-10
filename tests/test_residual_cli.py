"""Residual CLI commands end to end through the real parser."""

import json
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main
from test_cli_ops import invoke


def seed_cli(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    invoke(capsys, db, "init")
    invoke(capsys, db, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds")
    invoke(
        capsys,
        db,
        "residual-stream",
        "add",
        "--code",
        "STR-1",
        "--facility-id",
        "1",
        "--label",
        "Mixed rejects",
        "--kind",
        "rejects",
        "--contamination-limit-bp",
        "1000",
    )
    invoke(
        capsys,
        db,
        "disposal-contractor",
        "add",
        "--code",
        "CON-1",
        "--facility-id",
        "1",
        "--label",
        "Acme Landfill",
        "--permit-no",
        "EPR-123",
        "--gate-fee-cents-per-tonne",
        "4200",
        "--haul-cents-per-tonne",
        "1800",
        "--tax-cents-per-tonne",
        "9600",
    )
    invoke(
        capsys,
        db,
        "landfill-cell",
        "add",
        "--code",
        "CELL-1",
        "--facility-id",
        "1",
        "--contractor-id",
        "1",
        "--label",
        "Cell one",
        "--capacity-kg",
        "100000",
        "--opened-on",
        "2026-01-05",
    )


def test_residual_permissions_mapped() -> None:
    assert COMMAND_PERMISSIONS["dispatch-disposal-load"] == "residual.write"
    assert COMMAND_PERMISSIONS["accept-disposal-load"] == "residual.write"
    assert COMMAND_PERMISSIONS["issue-diversion-credit"] == "residual.write"
    assert COMMAND_PERMISSIONS["record-leachate-sample"] == "residual.write"
    assert COMMAND_PERMISSIONS["close-diversion-target"] == "residual.write"
    assert COMMAND_PERMISSIONS["cap-landfill-cell"] == "residual.write"
    assert COMMAND_PERMISSIONS["residual-report"] == "report.view"


def test_cli_dispatch_and_accept_load(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    result = invoke(
        capsys,
        db,
        "dispatch-disposal-load",
        "--code",
        "LOAD-1",
        "--facility-id",
        "1",
        "--stream-id",
        "1",
        "--contractor-id",
        "1",
        "--dispatched-on",
        "2026-02-03",
        "--net-kg",
        "12500",
        "--contamination-bp",
        "1600",
        "--cell-id",
        "1",
    )
    price = result["price"]
    assert isinstance(price, dict)
    assert price["total_cents"] == 198150
    assert price["tax_cents"] == 120000
    accepted = invoke(capsys, db, "accept-disposal-load", "--load-id", "1")
    cell = accepted["cell"]
    assert isinstance(cell, dict)
    assert cell["filled_kg"] == 12500
    assert cell["status"] == "filling"
    shown = invoke(capsys, db, "disposal-load", "show", "1")
    assert shown["status"] == "accepted"
    assert shown["surcharge_cents"] == 3150


def test_cli_credit_leachate_and_report(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    issued = invoke(
        capsys,
        db,
        "issue-diversion-credit",
        "--code",
        "CR-1",
        "--facility-id",
        "1",
        "--scheme",
        "diversion-plus",
        "--credited-on",
        "2026-02-01",
        "--diverted-kg",
        "25000",
        "--rate-cents-per-tonne",
        "3200",
        "--bonus-bp",
        "500",
        "--expires-on",
        "2026-12-31",
        "--stream-id",
        "1",
    )
    assert issued["value_cents"] == 84000
    sample = invoke(
        capsys,
        db,
        "record-leachate-sample",
        "--code",
        "LEA-1",
        "--facility-id",
        "1",
        "--cell-id",
        "1",
        "--sampled-on",
        "2026-02-10",
        "--sampler",
        "Ruth",
        "--ph-x10",
        "72",
        "--ammonia-mg-l-x10",
        "100",
        "--cod-mg-l",
        "500",
    )
    assert sample["verdict"] == "pass"
    assert sample["cell_status"] == "open"
    report = invoke(capsys, db, "residual-report", "--on", "2026-03-15")
    assert report["accepted_kg"] == 0
    assert report["outstanding_credit_cents"] == 84000
    assert report["remaining_capacity_kg"] == 100000
    leachate = report["leachate"]
    assert isinstance(leachate, dict)
    assert leachate["pass"] == 1


def test_cli_dispatch_over_capacity_exits_one(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    code = main(
        [
            "--db",
            str(db),
            "dispatch-disposal-load",
            "--code",
            "LOAD-9",
            "--facility-id",
            "1",
            "--stream-id",
            "1",
            "--contractor-id",
            "1",
            "--dispatched-on",
            "2026-02-03",
            "--net-kg",
            "100001",
            "--cell-id",
            "1",
        ]
    )
    assert code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"
    listed = invoke(capsys, db, "disposal-load", "list")
    assert listed["count"] == 0
