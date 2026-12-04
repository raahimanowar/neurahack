"""B-02 checks: clock, redaction, JSON logs, toggles and metrics."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone


def test_redact_masks_phone_and_email():
    from app.logging import redact

    value = "call 01712345678 or mail user@example.com today"
    masked = redact(value)
    assert "01712345678" not in masked
    assert "user@example.com" not in masked
    assert masked.count("[redacted]") == 2


def test_json_logger_emits_required_fields_and_never_raw_pii(capsys):
    from app.logging import get_logger

    logger = get_logger("test.shell")
    logger.info(
        "report text 01712345678 user@example.com",
        extra={"event": "ingest.row_rejected", "dma_id": "DMA-GUL-014"},
    )
    line = capsys.readouterr().out.strip().splitlines()[-1]
    payload = json.loads(line)
    assert payload["event"] == "ingest.row_rejected"
    assert payload["level"] == "INFO"
    assert payload["dma_id"] == "DMA-GUL-014"
    assert "ts" in payload
    assert "01712345678" not in line
    assert "user@example.com" not in line


def _isolated_clock(tmp_path, monkeypatch):
    from app import clock
    from app.db import conn as db

    path = tmp_path / "clock.db"
    monkeypatch.setenv("DB_PATH", str(path))
    own = db.connect(path)
    try:
        db.init_db(own)
    finally:
        own.close()
    return clock


def test_clock_is_forward_only(tmp_path, monkeypatch):
    clock = _isolated_clock(tmp_path, monkeypatch)
    clock.reset()
    start = clock.as_of()
    assert clock.advance_to(start + timedelta(hours=1)) is True
    assert clock.advance_to(start) is False
    assert clock.advance_to(start + timedelta(minutes=30)) is False
    assert clock.as_of() == start + timedelta(hours=1)


def test_clock_persists_and_resets(tmp_path, monkeypatch):
    clock = _isolated_clock(tmp_path, monkeypatch)
    clock.reset()
    target = clock.as_of() + timedelta(days=1)
    assert clock.advance_to(target) is True
    assert clock.as_of() == target
    clock.reset()
    assert clock.as_of() == clock.default()


def test_clock_can_join_a_caller_transaction(tmp_path, monkeypatch):
    """No commit/close by the clock; the ingest caller owns the transaction."""
    from app.db import conn as db

    clock = _isolated_clock(tmp_path, monkeypatch)
    own = db.connect(tmp_path / "clock.db")
    try:
        own.execute("BEGIN IMMEDIATE")
        target = clock.as_of(own) + timedelta(hours=2)
        assert clock.advance_to(target, own) is True
        assert clock.as_of(own) == target
        assert own.in_transaction is True
        own.execute("ROLLBACK")
        assert clock.as_of(own) == clock.default()
    finally:
        own.close()


def test_state_toggles():
    from app.state import disable, disabled_targets, is_disabled, restore

    restore()
    assert is_disabled("role:hydraulic") is False
    assert disable("role:hydraulic") is True
    assert disable("not-a-target") is False
    assert is_disabled("role:hydraulic") is True
    assert "role:hydraulic" in disabled_targets()
    restore()
    assert is_disabled("role:hydraulic") is False


def test_metrics_are_registered():
    from app import metrics

    for name in (
        "http_request_duration_seconds",
        "ingest_rows_total",
        "recompute_duration_seconds",
        "role_status",
        "fusion_rules_fired_total",
        "queue_mode",
        "case_transitions_total",
        "dma_confidence",
        "feed_degraded",
    ):
        base = name[:-6] if name.endswith("_total") else name
        assert getattr(metrics, name)._name == base


def test_health_and_metrics_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import clock
    import app.fixtures as fixtures
    from app.main import app

    _isolated_clock(tmp_path, monkeypatch)
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", "fresh")
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ready"
    assert health.json()["admin_token"] in ("ok", "insecure", "disabled")
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "http_request_duration_seconds" in metrics.text


def test_config_defaults():
    from app import config

    assert config.APP_PORT == 8000
    assert config.ADMIN_TOKEN != "" or config.ADMIN_TOKEN is None
    assert config.DATA_PACK_DIR.name.lower() == "data_pack"
