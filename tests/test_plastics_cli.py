"""Plastics CLI commands end to end, with permission mapping."""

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


def test_plastics_command_permissions() -> None:
    for command in (
        "receive-plastic-bale",
        "record-contamination-sample",
        "record-wash-run",
        "void-wash-run",
        "produce-flake-batch",
        "record-extrusion-run",
        "produce-pellet-lot",
        "plan-plastic-shipment",
        "dispatch-plastic-shipment",
    ):
        assert COMMAND_PERMISSIONS[command] == "plastics.write"
    assert COMMAND_PERMISSIONS["plastics-report"] == "report.view"


def test_plastics_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    facility = invoke(capsys, db, "facility add --code MRF1 --name 'North Plant' --city Leeds")
    assert facility["id"] == 1
    resin = invoke(
        capsys,
        db,
        "resin-type add --code PET-A --label 'PET clear' --resin-code pet "
        "--contamination-limit-bp 800 --min-purity-bp 9000 "
        "--bale-price-cents-per-kg 35 --flake-price-cents-per-kg 55 "
        "--pellet-price-cents-per-kg 85",
    )
    assert resin["status"] == "draft"
    resin = invoke(capsys, db, "resin-type transition 1 active")
    assert resin["status"] == "active"
    bale = invoke(
        capsys,
        db,
        "receive-plastic-bale --code BALE1 --facility-id 1 --resin-id 1 "
        "--received-on 2026-03-02 --gross-kg 1000 --contamination-bp 800",
    )
    assert bale["bale_grade"] == "standard"
    assert bale["net_kg"] == 920
    assert bale["total_cents"] == 28980
    assert bale["rejected"] is False
    sample = invoke(
        capsys,
        db,
        "record-contamination-sample --code SMP1 --facility-id 1 --bale-id 1 "
        "--sampled-on 2026-03-03 --sample-grams 1000 --contaminant-grams 80",
    )
    assert sample["contamination_bp"] == 800
    assert sample["verdict"] == "pass"
    wash = invoke(
        capsys,
        db,
        "record-wash-run --code WASH1 --facility-id 1 --bale-id 1 "
        "--run-on 2026-03-03 --input-kg 900 --washed-kg 810 --minutes 180",
    )
    assert wash["loss_kg"] == 90
    assert wash["loss_bp"] == 1000
    assert wash["throughput_kg_per_hour"] == 300
    flake = invoke(
        capsys,
        db,
        "produce-flake-batch --code FLAKE1 --facility-id 1 --bale-id 1 "
        "--produced-on 2026-03-04 --input-kg 810 --flake-kg 700 "
        "--fines-kg 60 --moisture-bp 200",
    )
    assert flake["yield_bp"] == 8641
    assert flake["dry_flake_kg"] == 686
    assert flake["total_cents"] == 38500
    extrusion = invoke(
        capsys,
        db,
        "record-extrusion-run --code EXT1 --facility-id 1 --flake-batch-id 1 "
        "--run-on 2026-03-05 --input-kg 700 --pellet-kg 630 --minutes 210",
    )
    assert extrusion["scrap_kg"] == 70
    assert extrusion["yield_bp"] == 9000
    assert extrusion["throughput_kg_per_hour"] == 200
    lot = invoke(
        capsys,
        db,
        "produce-pellet-lot --code PELLET1 --facility-id 1 --resin-id 1 "
        "--produced-on 2026-03-05 --weight-kg 630 --purity-bp 9500 "
        "--melt-flow-tenths 25 --flake-batch-id 1",
    )
    assert lot["total_cents"] == 48195
    assert lot["effective_price_cents_per_kg"] == 77
    assert lot["melt_flow_band"] == "moulding"
    shipment = invoke(
        capsys,
        db,
        "plan-plastic-shipment --code SHIP1 --facility-id 1 "
        "--planned-on 2026-03-06 --weight-kg 630 "
        "--price-cents-per-kg 95 --pellet-lot-id 1",
    )
    assert shipment["total_cents"] == 59850
    assert shipment["margin_cents"] == 11655
    dispatched = invoke(capsys, db, "dispatch-plastic-shipment --shipment-id 1")
    assert dispatched["weight_kg"] == 630
    assert dispatched["total_cents"] == 59850
    report = invoke(capsys, db, "plastics-report --facility-id 1")
    assert report["washed_kg"] == 810
    assert report["pellet_kg"] == 630
    assert report["shipped_kg"] == 630


def test_plastics_cli_error_is_json_exit_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    code = main(["--db", str(db), "void-wash-run", "--run-id", "99"])
    assert code == 1
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["error"] == "not_found"
