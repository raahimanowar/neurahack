"""Platform ↔ engine bridge: fresh-DB boot, engine snapshot serving, upload naming.

Track A's engine is replaced by a stub module so these tests pin the seam itself
(PLAN.md §3.1) whatever the merge state of `app.engine` is in this checkout.
"""

from __future__ import annotations

import sys
import types

import pytest
from fastapi.testclient import TestClient

import app.fixtures as fixtures
from app import runtime
from app.contracts import DmaDetail
from app.db import conn as db
from app.main import app


@pytest.fixture()
def no_fixture(monkeypatch):
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", None)


@pytest.fixture()
def stub_engine(monkeypatch, no_fixture):
    """A fake `app.engine` serving the B-04 fresh fixture as its snapshot."""
    snap = fixtures.load("fresh")
    module = types.ModuleType("app.engine")
    module.calls = []
    module.fail = False

    def recompute(reason, conn=None):
        module.calls.append(reason)
        if module.fail:
            raise RuntimeError("role exploded")
        return snap

    module.recompute = recompute
    module.current = lambda: snap
    module.dma_detail = lambda dma_id: DmaDetail(
        dma_id=dma_id, name="stub", zone_code="GUL", assessment=snap.items[0])
    monkeypatch.setitem(sys.modules, "app.engine", module)
    return module


def test_fresh_database_boots_and_applies_the_schema(no_fixture, tmp_path, monkeypatch):
    # "the engine is not merged yet": runtime.optional_module is stubbed to return None.
    # Do NOT delete sys.modules["app.engine"] — that would re-execute app/engine.py and
    # leave a *second* module object behind, so later imports would bind a different
    # engine with its own in-memory snapshot (the first module never gets the recompute).
    monkeypatch.setattr(runtime, "optional_module", lambda name: None)
    with TestClient(app) as client:  # runs the startup sequence
        response = client.get("/health")
    assert response.status_code == 503  # no snapshot without an engine, but no crash
    assert response.json()["db"] == "ok"
    conn = db.connect()
    try:
        assert "system_state" in db.table_names(conn)
    finally:
        conn.close()


def test_startup_recomputes_and_queue_serves_the_engine_snapshot(stub_engine):
    with TestClient(app) as client:
        queue = client.get("/api/v1/queue")
        health = client.get("/health")
    assert "startup" in stub_engine.calls
    assert queue.status_code == 200
    assert queue.headers["X-Snapshot-Version"] == "1"
    assert health.status_code == 200


def test_dma_detail_is_served_from_engine_memory(stub_engine):
    response = TestClient(app).get("/api/v1/dma/DMA-GUL-014")
    assert response.status_code == 200
    assert response.json()["name"] == "stub"


def test_failing_recompute_keeps_the_last_snapshot(stub_engine):
    stub_engine.fail = True
    snap = runtime.recompute("test")
    assert snap is not None and snap.snapshot_version == 1


def test_missing_module_is_none_and_never_raises():
    assert runtime.optional_module("app.not_merged_yet") is None


def test_fixture_wins_over_the_engine(stub_engine, monkeypatch):
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", "c")
    assert runtime.snapshot().items[0].evidence_frozen_at is not None


def test_upload_keeps_the_original_file_name(tmp_db, data_dir, no_fixture):
    client = TestClient(app)
    with open(data_dir / "samples" / "invalid_ingest.csv", "rb") as handle:
        response = client.post(
            "/api/v1/ingest/upload",
            files={"file": ("../../evil dir/invalid_ingest.csv", handle, "text/csv")},
        )
    assert response.status_code == 200
    assert response.json()["file"] == "invalid_ingest.csv"
    runs = client.get("/api/v1/ingest/runs").json()
    assert runs[0]["file"] == "invalid_ingest.csv"


def test_safe_name_strips_paths_and_odd_characters():
    from app.routes.ingest import safe_name

    assert safe_name("C:\\x\\..\\a b.csv") == "a_b.csv"
    assert safe_name("../../etc/passwd") == "passwd"
    assert safe_name("") == "upload"
