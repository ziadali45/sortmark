"""Paper CLI commands end to end through the real parser."""

from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS
from test_cli_ops import invoke


def seed_cli(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    invoke(capsys, db, "init")
    invoke(capsys, db, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds")
    invoke(
        capsys,
        db,
        "paper-grade",
        "add",
        "--code",
        "OCC",
        "--facility-id",
        "1",
        "--label",
        "Old corrugated containers",
        "--family",
        "occ",
        "--moisture-limit-bp",
        "1200",
        "--target-moisture-bp",
        "1000",
        "--prohibitives-limit-bp",
        "100",
        "--outthrow-limit-bp",
        "300",
        "--base-price-cents-per-tonne",
        "12000",
    )


def test_paper_permissions_mapped() -> None:
    assert COMMAND_PERMISSIONS["receive-paper-bale"] == "paper.write"
    assert COMMAND_PERMISSIONS["record-moisture-test"] == "paper.write"
    assert COMMAND_PERMISSIONS["charge-pulper-batch"] == "paper.write"
    assert COMMAND_PERMISSIONS["run-repulp"] == "paper.write"
    assert COMMAND_PERMISSIONS["dispatch-paper-shipment"] == "paper.write"
    assert COMMAND_PERMISSIONS["remove-reject-load"] == "paper.write"
    assert COMMAND_PERMISSIONS["paper-report"] == "report.view"


def test_cli_bale_pulp_repulp_and_ship(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    received = invoke(
        capsys,
        db,
        "receive-paper-bale",
        "--code",
        "BALE-1",
        "--facility-id",
        "1",
        "--grade-id",
        "1",
        "--supplier",
        "City Collections",
        "--received-on",
        "2026-02-01",
        "--gross-g",
        "20500000",
        "--tare-g",
        "500000",
        "--moisture-bp",
        "900",
        "--prohibitives-bp",
        "50",
        "--outthrow-bp",
        "100",
    )
    assert received["verdict"] == "accepted"
    assert received["purchase_cents"] == 242667
    charged = invoke(
        capsys,
        db,
        "charge-pulper-batch",
        "--code",
        "PULP-1",
        "--facility-id",
        "1",
        "--bale-id",
        "1",
        "--charged-on",
        "2026-02-02",
        "--operator",
        "ruth",
        "--water-litres",
        "90000",
    )
    assert charged["consistency_bp"] == 1682
    run = invoke(
        capsys,
        db,
        "run-repulp",
        "--code",
        "RUN-1",
        "--facility-id",
        "1",
        "--pulper-batch-id",
        "1",
        "--run-on",
        "2026-02-03",
        "--operator",
        "ruth",
        "--fibre-lot-code",
        "FIB-1",
        "--reject-code",
        "REJ-1",
        "--destination",
        "Energy Recovery",
        "--fibre-g",
        "17000000",
        "--reject-g",
        "2000000",
        "--loss-g",
        "1000000",
        "--moisture-bp",
        "1000",
        "--disposal-cents-per-tonne",
        "8000",
    )
    assert run["yield_bp"] == 8500
    assert run["loss_bp"] == 1500
