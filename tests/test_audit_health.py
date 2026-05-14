from pathlib import Path

import pytest

from sortmark.audit import AUDIT_MIGRATION, audit_counts, audit_trail, record_audit
from sortmark.observability import (
    capture_error,
    health,
    init_error_tracking,
    parse_sample_rate,
    render_metrics,
)
from sortmark.store import Store
from sortmark.validation import ValidationError


def make_store(tmp_path: Path) -> Store:
    store = Store(tmp_path / "plant.db")
    store.migrate([AUDIT_MIGRATION])
    return store


def test_audit_trail_round_trip(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with store.transaction() as conn:
        record_audit(
            conn,
            actor="ops",
            action="create",
            entity="facility",
            record_id=1,
            detail={"code": "MRF1"},
        )
    trail = audit_trail(store, entity="facility")
    assert len(trail) == 1
    assert trail[0]["actor"] == "ops"
    assert trail[0]["detail"] == {"code": "MRF1"}
    assert audit_counts(store) == [{"entity": "facility", "action": "create", "events": 1}]
    store.close()


def test_health_ok_and_metrics_render(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    result = health(store)
    assert result["status"] == "ok"
    assert result["migrations_applied"] == [1]
    assert "audit_log" in result["tables"]  # type: ignore[operator]
    assert "sortmark_commands_total" in render_metrics()
    store.close()


def test_sample_rate_parsing_is_exact() -> None:
    assert parse_sample_rate(None) == 0.0
    assert parse_sample_rate("") == 0.0
    assert parse_sample_rate("0") == 0.0
    assert parse_sample_rate("0.25") == 0.25
    assert parse_sample_rate("1") == 1.0
    for raw in ("-0.1", "1.01", "soon"):
        with pytest.raises(ValidationError):
            parse_sample_rate(raw)


def test_error_tracking_is_off_without_a_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_error_tracking() is False
    assert init_error_tracking("") is False
    assert capture_error(RuntimeError("boom")) is False


def test_health_command_exit_code_reflects_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sortmark import cli, cli_core

    db = str(tmp_path / "plant.db")
    assert cli.main(["--db", db, "health"]) == 0
    monkeypatch.setattr(cli_core, "health", lambda store: {"status": "degraded"})
    assert cli.main(["--db", db, "health"]) == 1
