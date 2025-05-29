"""Tyre CLI commands end to end, with permission mapping."""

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


def test_tyres_command_permissions() -> None:
    for command in (
        "receive-tyre-lot",
        "shred-tyre-lot",
        "produce-crumb-lot",
        "plan-rubber-shipment",
        "dispatch-rubber-shipment",
        "set-tyre-target",
        "assess-tyre-target",
    ):
        assert COMMAND_PERMISSIONS[command] == "tyres.write"
    assert COMMAND_PERMISSIONS["tyres-report"] == "report.view"


def test_tyres_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    facility = invoke(capsys, db, "facility add --code MRF1 --name 'North Plant' --city Leeds")
    assert facility["id"] == 1
    source = invoke(
        capsys,
        db,
        "tyre-source add --code GARAGE-A --label 'City garages' --source-kind garage "
        "--wear-limit-bp 8500 --min-crumb-purity-bp 9200 "
        "--lot-price-cents-per-kg 12 --crumb-price-cents-per-kg 45 "
        "--steel-price-cents-per-kg 30 --fluff-price-cents-per-kg 8",
    )
    assert source["status"] == "draft"
    source = invoke(capsys, db, "tyre-source transition 1 active")
    assert source["status"] == "active"
    lot = invoke(
        capsys,
        db,
        "receive-tyre-lot --code LOT1 --facility-id 1 --source-id 1 "
        "--received-on 2026-03-02 --tyre-count 100 "
        "--gross-grams 1000000 --wear-bp 4000",
    )
    assert lot["wear_grade"] == "standard"
    assert lot["usable_grams"] == 600000
    assert lot["total_cents"] == 6120
    assert lot["rejected"] is False
    shred = invoke(
        capsys,
        db,
        "shred-tyre-lot --code SHRED1 --crumb-code CRUMB1 --steel-code STEEL1 "
        "--fluff-code FLUFF1 --facility-id 1 --tyre-lot-id 1 "
        "--shredded-on 2026-03-03 --input-grams 600000 --crumb-grams 360000 "
        "--steel-grams 90000 --fluff-grams 60000 --minutes 120 --mesh-size 40 "
        "--crumb-purity-bp 9600 --steel-purity-bp 9600 --fluff-moisture-bp 1000",
    )
    assert shred["recovery_bp"] == 8500
    assert shred["waste_grams"] == 90000
    assert shred["crumb_total_cents"] == 17140
    assert shred["recovered_value_cents"] == 20272
    crumb = invoke(
        capsys,
        db,
        "produce-crumb-lot --code CRUMB2 --facility-id 1 --source-id 1 "
        "--produced-on 2026-03-05 --weight-grams 360000 --mesh-size 40 "
        "--purity-bp 9600",
    )
    assert crumb["total_cents"] == 17140
    assert crumb["effective_price_cents_per_kg"] == 48
    assert crumb["mesh_band"] == "fine"
    shipment = invoke(
        capsys,
        db,
        "plan-rubber-shipment --code SHIP1 --facility-id 1 "
        "--planned-on 2026-03-04 --weight-grams 360000 "
        "--price-cents-per-kg 55 --crumb-lot-id 1",
    )
    assert shipment["total_cents"] == 19800
    assert shipment["margin_cents"] == 2660
    dispatched = invoke(capsys, db, "dispatch-rubber-shipment --shipment-id 1")
    assert dispatched["weight_grams"] == 360000
    assert dispatched["total_cents"] == 19800
    target = invoke(
        capsys,
        db,
        "set-tyre-target --code TARGET1 --facility-id 1 "
        "--label 'March recovery' --period-start 2026-03-01 "
        "--period-days 31 --target-grams 500000",
    )
    assert target["target_grams"] == 500000
    assert target["daily_rate_grams"] == 16129
    assessed = invoke(capsys, db, "assess-tyre-target --target-id 1")
    assert assessed["outcome"] == "met"
    assert assessed["achieved_grams"] == 600000
    assert assessed["attainment_bp"] == 12000
    report = invoke(capsys, db, "tyres-report --facility-id 1")
    assert report["recovered_grams"] == 510000
    assert report["crumb_grams"] == 720000
    assert report["shipped_grams"] == 360000


def test_tyres_cli_error_is_json_exit_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    code = main(["--db", str(db), "dispatch-rubber-shipment", "--shipment-id", "99"])
    assert code == 1
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["error"] == "not_found"
