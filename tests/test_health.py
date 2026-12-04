"""B-07 checks: readiness rules and Prometheus metrics endpoint."""

from __future__ import annotations

import sqlite3

import app.fixtures as fixtures
import app.routes.health as health_module
from fastapi.testclient import TestClient

from app.main import app


def _client(tmp_db, monkeypatch, fixture=None):
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", fixture)
    return TestClient(app)


def test_health_is_503_until_first_snapshot(tmp_db, monkeypatch):
    response = _client(tmp_db, monkeypatch).get("/health")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "starting"
    assert payload["db"] == "ok"
    assert payload["snapshot_version"] is None
    assert set(payload["roles"].values()) == {"unavailable"}
    assert response.headers["X-Policy-Version"] == "none"


def test_health_is_200_with_a_snapshot(tmp_db, monkeypatch):
    response = _client(tmp_db, monkeypatch, "fresh").get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["db"] == "ok"
    assert payload["seeded"] is False  # no dma rows inserted in this test
    assert payload["mode"] == "normal"
    assert payload["policy_version"] == "policy-1.0"
    assert payload["snapshot_version"] == 1
    assert set(payload["roles"].values()) == {"ok"}
    assert payload["admin_token"] in ("ok", "insecure", "disabled")
    assert response.headers["X-Policy-Version"] == "policy-1.0"
    assert response.headers["X-Snapshot-Version"] == "1"


def test_degraded_roles_keep_200_with_degraded_status(tmp_db, monkeypatch):
    response = _client(tmp_db, monkeypatch, "c").get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["roles"]["hydraulic"] == "degraded"


def test_db_failure_is_503_not_a_traceback(tmp_db, monkeypatch):
    def boom(*_args, **_kwargs):
        raise sqlite3.OperationalError("database unavailable")

    monkeypatch.setattr(health_module.db, "connect", boom)
    response = _client(tmp_db, monkeypatch, "fresh").get("/health")
    assert response.status_code == 503
    assert response.json()["db"] == "error"
    assert "traceback" not in response.text.lower()


def test_metrics_lists_the_required_metric_families(tmp_db, monkeypatch):
    response = _client(tmp_db, monkeypatch).get("/metrics")
    assert response.status_code == 200
    for name in (
        "http_request_duration_seconds", "ingest_rows_total", "recompute_duration_seconds",
        "role_status", "fusion_rules_fired_total", "queue_mode", "case_transitions_total",
        "dma_confidence", "feed_degraded",
    ):
        assert f"# HELP {name}" in response.text, name
