"""Timber CLI commands end to end through the real parser."""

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
        "timber-source",
        "add",
        "--code",
        "DEMO",
        "--facility-id",
        "1",
        "--label",
        "Demolition softwood",
        "--source-kind",
        "demolition",
        "--max-grade-band",
        "painted",
        "--moisture-limit-bp",
        "3500",
        "--target-moisture-bp",
        "2000",
        "--contamination-limit-bp",
        "500",
        "--base-price-cents-per-tonne",
        "9000",
        "--mulch-price-cents-per-tonne",
        "16000",
        "--energy-cents-per-gj",
        "600",
    )


def test_timber_permissions_mapped() -> None:
    assert COMMAND_PERMISSIONS["receive-timber-lot"] == "timber.write"
    assert COMMAND_PERMISSIONS["record-contamination-check"] == "timber.write"
    assert COMMAND_PERMISSIONS["start-chip-batch"] == "timber.write"
    assert COMMAND_PERMISSIONS["run-chip"] == "timber.write"
    assert COMMAND_PERMISSIONS["dispatch-biomass-shipment"] == "timber.write"
    assert COMMAND_PERMISSIONS["assess-timber-target"] == "timber.write"
    assert COMMAND_PERMISSIONS["timber-report"] == "report.view"


def test_cli_lot_chip_and_run(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    received = invoke(
        capsys,
        db,
        "receive-timber-lot",
        "--code",
        "LOT-1",
        "--facility-id",
        "1",
        "--source-id",
        "1",
        "--supplier",
        "City Demolition",
        "--received-on",
        "2026-02-01",
        "--gross-g",
        "20500000",
        "--tare-g",
        "500000",
        "--moisture-bp",
        "2000",
        "--contamination-bp",
        "100",
    )
    assert received["verdict"] == "accepted"
    assert received["grade_band"] == "clean"
    assert received["purchase_cents"] == 180000
    started = invoke(
        capsys,
        db,
        "start-chip-batch",
        "--code",
        "CHIP-1",
        "--facility-id",
        "1",
        "--lot-id",
        "1",
        "--chipped-on",
        "2026-02-02",
        "--operator",
        "ruth",
        "--screen-mm",
        "50",
    )
    batch = started["batch"]
    assert isinstance(batch, dict)
    assert batch["input_g"] == 20000000
    run = invoke(
        capsys,
        db,
        "run-chip",
        "--facility-id",
        "1",
        "--chip-batch-id",
        "1",
        "--run-on",
        "2026-02-03",
        "--chip-lot-code",
        "CHIPLOT-1",
        "--mulch-lot-code",
        "MULCH-1",
        "--chip-g",
        "14000000",
        "--mulch-g",
        "4000000",
        "--fines-g",
        "1000000",
        "--loss-g",
        "1000000",
        "--moisture-bp",
        "2000",
        "--ash-bp",
        "200",
    )
    assert run["chip_yield_bp"] == 7000
    assert run["mulch_yield_bp"] == 2000
    assert run["loss_bp"] == 1000
