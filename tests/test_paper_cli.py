"""Paper CLI commands end to end through the real parser."""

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


def test_cli_ship_report_and_error(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    invoke(
        capsys,
        db,
        "fibre-lot",
        "add",
        "--code",
        "FIB-1",
        "--facility-id",
        "1",
        "--grade-id",
        "1",
        "--produced-on",
        "2026-02-03",
        "--net-g",
        "17000000",
        "--stock-g",
        "17000000",
        "--moisture-bp",
        "1000",
    )
    tested = invoke(
        capsys,
        db,
        "record-moisture-test",
        "--code",
        "MT-1",
        "--facility-id",
        "1",
        "--tested-on",
        "2026-02-03",
        "--tester",
        "amy",
        "--sample-wet-g",
        "1000",
        "--sample-dry-g",
        "900",
        "--fibre-lot-id",
        "1",
    )
    assert tested["moisture_bp"] == 1000
    shipped = invoke(
        capsys,
        db,
        "dispatch-paper-shipment",
        "--code",
        "SHP-1",
        "--facility-id",
        "1",
        "--fibre-lot-id",
        "1",
        "--buyer",
        "Board Mill",
        "--shipped-on",
        "2026-02-04",
        "--net-g",
        "10000000",
        "--moisture-bp",
        "1000",
        "--haul-cents",
        "5000",
    )
    price = shipped["price"]
    assert isinstance(price, dict)
    assert price["net_cents"] == 115000
    shown = invoke(capsys, db, "paper-shipment", "show", "1")
    assert shown["status"] == "dispatched"
    assert shown["billable_g"] == 10000000
    delivered = invoke(capsys, db, "deliver-paper-shipment", "--shipment-id", "1")
    assert delivered["net_cents"] == 115000
    report = invoke(capsys, db, "paper-report", "--on", "2026-02-28")
    assert report["fibre_stock_g"] == 7000000
    assert report["shipped_net_cents"] == 115000
    assert (
        main(
            [
                "--db",
                str(db),
                "dispatch-paper-shipment",
                "--code",
                "SHP-X",
                "--facility-id",
                "1",
                "--fibre-lot-id",
                "1",
                "--buyer",
                "Board Mill",
                "--shipped-on",
                "2026-02-05",
                "--net-g",
                "7000001",
                "--moisture-bp",
                "1000",
            ]
        )
        == 1
    )
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"
