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


def test_cli_ship_target_report_and_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    invoke(
        capsys,
        db,
        "chip-lot",
        "add",
        "--code",
        "CHIPLOT-1",
        "--facility-id",
        "1",
        "--source-id",
        "1",
        "--produced-on",
        "2026-02-03",
        "--net-g",
        "14000000",
        "--stock-g",
        "14000000",
        "--moisture-bp",
        "2000",
        "--ash-bp",
        "200",
    )
    tested = invoke(
        capsys,
        db,
        "record-contamination-check",
        "--code",
        "CHK-1",
        "--facility-id",
        "1",
        "--checked-on",
        "2026-02-03",
        "--tester",
        "amy",
        "--sample-wet-g",
        "1000",
        "--sample-dry-g",
        "800",
        "--contaminant-g",
        "30",
        "--chip-lot-id",
        "1",
    )
    assert tested["moisture_bp"] == 2000
    assert tested["contamination_bp"] == 300
    shipped = invoke(
        capsys,
        db,
        "dispatch-biomass-shipment",
        "--code",
        "SHP-1",
        "--facility-id",
        "1",
        "--product",
        "chip",
        "--stock-lot-id",
        "1",
        "--buyer",
        "Energy Plant",
        "--shipped-on",
        "2026-02-04",
        "--net-g",
        "10000000",
        "--moisture-bp",
        "2000",
        "--haul-cents",
        "5000",
    )
    price = shipped["price"]
    assert isinstance(price, dict)
    assert price["net_cents"] == 85000
    assert shipped["energy_mj"] == 141120
    assert shipped["energy_cents"] == 84672
    shown = invoke(capsys, db, "biomass-shipment", "show", "1")
    assert shown["status"] == "dispatched"
    assert shown["billable_g"] == 10000000
    delivered = invoke(capsys, db, "deliver-biomass-shipment", "--shipment-id", "1")
    assert delivered["net_cents"] == 85000
    invoke(
        capsys,
        db,
        "timber-target",
        "add",
        "--code",
        "TGT-1",
        "--facility-id",
        "1",
        "--label",
        "February intake",
        "--starts-on",
        "2026-02-01",
        "--ends-on",
        "2026-02-28",
        "--target-g",
        "25000000",
    )
    assessed = invoke(capsys, db, "assess-timber-target", "--target-id", "1")
    assert assessed["achieved_g"] == 0
    assert assessed["attainment_bp"] == 0
    assert assessed["standing"] == "at_risk"
    report = invoke(capsys, db, "timber-report", "--on", "2026-02-28")
    assert report["chip_stock_g"] == 4000000
    assert report["shipped_net_cents"] == 85000
    assert report["shipped_energy_mj"] == 141120
    assert (
        main(
            [
                "--db",
                str(db),
                "dispatch-biomass-shipment",
                "--code",
                "SHP-X",
                "--facility-id",
                "1",
                "--product",
                "chip",
                "--stock-lot-id",
                "1",
                "--buyer",
                "Energy Plant",
                "--shipped-on",
                "2026-02-05",
                "--net-g",
                "4000001",
                "--moisture-bp",
                "2000",
            ]
        )
        == 1
    )
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"
