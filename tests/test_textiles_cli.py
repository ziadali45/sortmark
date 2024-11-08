"""Textile CLI commands end to end, with permission mapping."""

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


def test_textiles_command_permissions() -> None:
    for command in (
        "receive-textile-lot",
        "record-sorting-run",
        "void-sorting-run",
        "grade-garment-batch",
        "plan-rag-cutting",
        "complete-rag-cutting",
        "press-fibre-bale",
        "set-textile-target",
        "close-textile-target",
    ):
        assert COMMAND_PERMISSIONS[command] == "textiles.write"
    assert COMMAND_PERMISSIONS["textiles-report"] == "report.view"


def test_textiles_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    facility = invoke(capsys, db, "facility add --code MRF1 --name 'North Plant' --city Leeds")
    assert facility["id"] == 1
    source = invoke(
        capsys,
        db,
        "textile-source add --code BANK1 --facility-id 1 "
        "--label 'Charity banks' --expected-kg-per-week 4000",
    )
    assert source["status"] == "active"
    assert source["contamination_limit_bp"] == 1500
    lot = invoke(
        capsys,
        db,
        "receive-textile-lot --code LOT1 --facility-id 1 --source-id 1 "
        "--received-on 2026-03-02 --gross-kg 2000 --contamination-bp 1000 "
        "--cotton-bp 6000 --polyester-bp 2500 --wool-bp 1000 --other-bp 500",
    )
    assert lot["net_kg"] == 1800
    assert lot["dominant_fibre"] == "cotton"
    assert lot["rejected"] is False
    run = invoke(
        capsys,
        db,
        "record-sorting-run --code RUN1 --facility-id 1 --lot-id 1 "
        "--run-on 2026-03-03 --input-kg 1700 --reuse-kg 600 "
        "--rag-kg 500 --fibre-kg 400 --minutes 240",
    )
    assert run["recovered_kg"] == 1500
    assert run["yield_bp"] == 8823
    assert run["throughput_kg_per_hour"] == 425
    batch = invoke(
        capsys,
        db,
        "grade-garment-batch --code REUSE1 --facility-id 1 --lot-id 1 "
        "--graded-on 2026-03-04 --wear-score-bp 1500 "
        "--item-count 1200 --weight-kg 480",
    )
    assert batch["reuse_grade"] == "premium"
    assert batch["total_cents"] == 86400
    order = invoke(
        capsys,
        db,
        "plan-rag-cutting --code RAG1 --facility-id 1 --lot-id 1 "
        "--ordered-on 2026-03-04 --input-kg 500 --price-cents-per-kg 18",
    )
    order_record = order["order"]
    assert isinstance(order_record, dict)
    assert order_record["status"] == "planned"
    completed = invoke(capsys, db, "complete-rag-cutting --order-id 1 --output-kg 430")
    assert completed["yield_bp"] == 8600
    assert completed["total_cents"] == 7740
    grade = invoke(
        capsys,
        db,
        "fibre-grade add --code COTTON-A --label 'Cotton A' "
        "--min-purity-bp 8000 --price-cents-per-kg 41",
    )
    assert grade["status"] == "draft"
    grade = invoke(capsys, db, "fibre-grade transition 1 active")
    assert grade["status"] == "active"
    bale = invoke(
        capsys,
        db,
        "press-fibre-bale --code BALE1 --facility-id 1 --grade-id 1 "
        "--produced-on 2026-03-05 --weight-kg 333 --purity-bp 9000 --lot-id 1",
    )
    assert bale["total_cents"] == 12288
    assert bale["effective_price_cents_per_kg"] == 37
    report = invoke(capsys, db, "textiles-report --facility-id 1")
    assert report["recovered_kg"] == 1500
    target = invoke(
        capsys,
        db,
        "set-textile-target --code TGT2026 --facility-id 1 "
        "--label '2026 recovery' --period-start 2026-01-01 "
        "--period-days 365 --target-kg 500000",
    )
    assert target["weekly_rate_kg"] == 9589
    closed = invoke(capsys, db, "close-textile-target --target-id 1 --current-kg 512500")
    assert closed["outcome"] == "met"
    assert closed["attainment_bp"] == 10250


def test_textiles_cli_error_is_json_exit_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    code = main(["--db", str(db), "void-sorting-run", "--run-id", "99"])
    assert code == 1
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["error"] == "not_found"
