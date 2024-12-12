"""Glass CLI commands end to end through the real parser."""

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
        "cullet-source",
        "add",
        "--code",
        "SRC-1",
        "--facility-id",
        "1",
        "--label",
        "Kerbside clear",
        "--kind",
        "kerbside",
        "--colour",
        "clear",
        "--contamination-limit-bp",
        "500",
        "--purchase-cents-per-tonne",
        "1200",
    )
    invoke(
        capsys,
        db,
        "cullet-bunker",
        "add",
        "--code",
        "BNK-CLR",
        "--facility-id",
        "1",
        "--label",
        "Clear bunker",
        "--colour",
        "clear",
        "--capacity-kg",
        "100000",
    )


def test_glass_permissions_mapped() -> None:
    assert COMMAND_PERMISSIONS["receive-cullet-lot"] == "glass.write"
    assert COMMAND_PERMISSIONS["run-colour-sort"] == "glass.write"
    assert COMMAND_PERMISSIONS["record-cullet-check"] == "glass.write"
    assert COMMAND_PERMISSIONS["feed-furnace-batch"] == "glass.write"
    assert COMMAND_PERMISSIONS["dispatch-cullet-shipment"] == "glass.write"
    assert COMMAND_PERMISSIONS["close-glass-target"] == "glass.write"
    assert COMMAND_PERMISSIONS["glass-report"] == "report.view"


def test_cli_receive_sort_and_ship(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    received = invoke(
        capsys,
        db,
        "receive-cullet-lot",
        "--code",
        "LOT-1",
        "--facility-id",
        "1",
        "--source-id",
        "1",
        "--received-on",
        "2026-02-01",
        "--net-kg",
        "20000",
        "--clear-bp",
        "7000",
        "--green-bp",
        "2000",
        "--amber-bp",
        "800",
        "--other-bp",
        "200",
        "--contamination-bp",
        "300",
    )
    assert received["verdict"] == "accepted"
    assert received["purchase_cents"] == 24000
    sorted_run = invoke(
        capsys,
        db,
        "run-colour-sort",
        "--code",
        "RUN-1",
        "--facility-id",
        "1",
        "--lot-id",
        "1",
        "--bunker-id",
        "1",
        "--run-on",
        "2026-02-02",
        "--operator",
        "ruth",
        "--target-colour",
        "clear",
        "--input-kg",
        "20000",
        "--accepted-kg",
        "17000",
        "--reject-kg",
        "2000",
        "--fines-kg",
        "1000",
        "--purity-bp",
        "9850",
    )
    assert sorted_run["yield_bp"] == 8500
    shipped = invoke(
        capsys,
        db,
        "dispatch-cullet-shipment",
        "--code",
        "SHP-1",
        "--facility-id",
        "1",
        "--bunker-id",
        "1",
        "--buyer",
        "Flint Glass Co",
        "--grade",
        "flint",
        "--shipped-on",
        "2026-02-04",
        "--net-kg",
        "10000",
        "--price-cents-per-tonne",
        "4500",
        "--contamination-bp",
        "300",
        "--haul-cents",
        "2000",
    )
    price = shipped["price"]
    assert isinstance(price, dict)
    assert price["net_cents"] == 42100
    shown = invoke(capsys, db, "cullet-shipment", "show", "1")
    assert shown["status"] == "dispatched"
    assert shown["deduction_cents"] == 900
    report = invoke(capsys, db, "glass-report", "--on", "2026-02-28")
    assert report["bunker_stock_kg"] == 7000
    assert report["shipped_net_cents"] == 42100
    assert report["sorted_kg"] == 17000


def test_cli_check_feed_target_and_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = tmp_path / "plant.db"
    seed_cli(capsys, db)
    invoke(
        capsys,
        db,
        "cullet-bunker",
        "update",
        "1",
        "--stock-kg",
        "17000",
    )
    checked = invoke(
        capsys,
        db,
        "record-cullet-check",
        "--code",
        "CHK-1",
        "--facility-id",
        "1",
        "--checked-on",
        "2026-02-02",
        "--checker",
        "amy",
        "--grade",
        "flint",
        "--ceramic-bp",
        "5",
        "--metal-bp",
        "2",
        "--organic-bp",
        "50",
        "--bunker-id",
        "1",
    )
    assert checked["verdict"] == "pass"
    assert checked["total_bp"] == 57
    fed = invoke(
        capsys,
        db,
        "feed-furnace-batch",
        "--code",
        "FEED-1",
        "--facility-id",
        "1",
        "--bunker-id",
        "1",
        "--fed-on",
        "2026-02-03",
        "--grade",
        "flint",
        "--net-kg",
        "6000",
        "--cullet-share-bp",
        "6000",
    )
    assert fed["virgin_displaced_kg"] == 3600
    voided = invoke(capsys, db, "void-furnace-feed", "--batch-id", "1")
    bunker = voided["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 17000
    invoke(
        capsys,
        db,
        "glass-target",
        "add",
        "--code",
        "GT-1",
        "--facility-id",
        "1",
        "--period-start",
        "2026-02-01",
        "--target-bp",
        "8000",
    )
    closed = invoke(
        capsys,
        db,
        "close-glass-target",
        "--target-id",
        "1",
        "--inbound-kg",
        "10000",
        "--recovered-kg",
        "9000",
    )
    assert closed["outcome"] == "met"
    assert closed["attainment_bp"] == 11250
    assert (
        main(
            [
                "--db",
                str(db),
                "feed-furnace-batch",
                "--code",
                "FEED-X",
                "--facility-id",
                "1",
                "--bunker-id",
                "1",
                "--fed-on",
                "2026-02-03",
                "--grade",
                "flint",
                "--net-kg",
                "17001",
            ]
        )
        == 1
    )
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"
