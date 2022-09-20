from pathlib import Path

from sortmark.audit import AUDIT_MIGRATION, audit_counts, audit_trail, record_audit
from sortmark.observability import health, render_metrics
from sortmark.store import Store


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
