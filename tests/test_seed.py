"""A-10: seed + reset (ARCHITECTURE.md §5.1, §14.3; PLAN.md §3.1; TASKS.md A-10)."""

from __future__ import annotations

import logging
from datetime import datetime

import pytest

import app.engine as engine
import app.ingest.seed as seed_mod
from app.ingest import ingest_file
from app.ingest.seed import reset, seed_if_empty

EXPECTED = {"dma": 8, "landmark": 8, "critical_site": 5, "crew": 5, "work_order": 4, "pressure_event": 3,
            "sensor_feed": 3, "dma_metric": 17 + 8 * 28, "metrics_eval": 5, "citizen_report": 5, "cases": 4,
            "case_audit": 4}
CANON_TABLES = ["dma", "landmark", "critical_site", "crew", "work_order", "pressure_event", "sensor_feed",
                "dma_metric", "dma_status", "metrics_eval", "citizen_report", "cases", "case_audit", "system_state"]


def _count(db, t):
    return db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]


def _dump(db) -> dict:
    """Canonical DB content (wall-clock bookkeeping in ingest_run/queue_snapshot excluded)."""
    out = {}
    for t in CANON_TABLES:
        cols = [r[1] for r in db.execute(f"PRAGMA table_info({t})") if r[1] not in ("ingest_id",)]
        out[t] = sorted(tuple(r) for r in db.execute(f"SELECT {', '.join(cols)} FROM {t}"))
    return out


class _Sink(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


def test_seed_loads_everything_once(tmp_db):
    sink = _Sink()
    logging.getLogger("app.ingest.seed").addHandler(sink)
    try:
        assert seed_if_empty(tmp_db) is True
    finally:
        logging.getLogger("app.ingest.seed").removeHandler(sink)
    for t, n in EXPECTED.items():
        assert _count(tmp_db, t) == n, t
    geoms = {d: g is not None for d, g in tmp_db.execute("SELECT dma_id, geom_json FROM dma")}
    assert [d for d, has in geoms.items() if has] == ["DMA-GUL-014", "DMA-MDP-007"]  # other 6 stay null
    assert {s for (s,) in tmp_db.execute("SELECT DISTINCT source FROM dma_metric")} == {"sample", "generated"}
    assert {c for (c,) in tmp_db.execute("SELECT case_id FROM cases")} == {"CASE-WO-8831", "CASE-WO-9012",
                                                                         "CASE-WO-9100", "CASE-WO-9155"}
    done = [r for r in sink.records if getattr(r, "event", "") == "seed.completed"]
    print(done[0].getMessage())
    assert len(done) == 1 and "dma_metrics=17" in done[0].getMessage() and "cases=4" in done[0].getMessage()
    assert tmp_db.execute("SELECT value FROM system_state WHERE key='seed_version'").fetchone()[0] == "seed-1.0"


def test_seed_skips_invalid_and_holdout(tmp_db):
    seed_if_empty(tmp_db)
    assert _count(tmp_db, "ingest_reject") == 0                            # invalid_ingest.csv never seeded
    assert not tmp_db.execute("SELECT 1 FROM dma_metric WHERE ts LIKE '2025-12-02%'").fetchone()  # holdout/scenarios
    files = {f for (f,) in tmp_db.execute("SELECT file FROM ingest_run")}
    assert "invalid_ingest.csv" not in files and "holdout_injection.csv" not in files


def test_seed_is_once_only(tmp_db):
    assert seed_if_empty(tmp_db) is True
    before = _dump(tmp_db)
    assert seed_if_empty(tmp_db) is False
    assert _dump(tmp_db) == before


def test_seed_own_connection_uses_db_path(tmp_db):
    assert seed_if_empty() is True                     # no conn: DB_PATH (this test's DB)
    assert _count(tmp_db, "dma") == 8


def test_seed_failure_stores_nothing(tmp_db, monkeypatch):
    real = seed_mod.ingest_file

    def flaky(path, source, conn=None):
        if path.name == "dma_metrics.csv":
            raise RuntimeError("disk full")
        return real(path, source, conn=conn)

    monkeypatch.setattr(seed_mod, "ingest_file", flaky)
    with pytest.raises(RuntimeError):
        seed_if_empty(tmp_db)
    assert _count(tmp_db, "dma") == 0 and _count(tmp_db, "cases") == 0   # all or nothing
    monkeypatch.setattr(seed_mod, "ingest_file", real)
    assert seed_if_empty(tmp_db) is True                                   # and it can be retried


def test_reset_returns_to_identical_canonical_state(tmp_db, data_dir):
    import app.clock as clock

    seed_if_empty(tmp_db)
    # The canonical state is the *booted* state: the seed plus the first recompute, which
    # is exactly what the app does on startup and what reset() returns to. The recompute
    # copies the engine's recommended next step onto the open cases that have none.
    engine.recompute("boot", conn=tmp_db)
    fresh = _dump(tmp_db)
    # change everything: scenarios B/C/E, a clock jump, a case closure, an upload
    for rel, src in [("scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b"),
                     ("scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c"),
                     ("scenario_e_case_closure/work_order_update.json", "scenario_e"),
                     ("scenario_e_case_closure/dma_metrics_normalize.csv", "scenario_e")]:
        ingest_file(data_dir / "scenarios" / rel, src, conn=tmp_db)
    ingest_file(data_dir / "samples/invalid_ingest.csv", "upload", conn=tmp_db)
    clock.advance_to(datetime.fromisoformat("2025-12-03T00:00:00+00:00"), tmp_db)
    assert _dump(tmp_db) != fresh
    reset(tmp_db)
    assert _dump(tmp_db) == fresh
    assert clock.as_of(tmp_db) == datetime.fromisoformat("2025-12-01T18:00:00+00:00")
    assert tmp_db.execute("SELECT MIN(id) FROM ingest_run").fetchone()[0] == 1   # counters reset too
    snap = engine.current()
    assert snap is not None and snap.snapshot_version == 1 and len(snap.items) == 8
    assert snap.roles["temporal"] == "ok" and snap.roles["reports"] == "ok"
    engine.reset_memory()


def test_reset_twice_is_stable(tmp_db):
    seed_if_empty(tmp_db)
    reset(tmp_db)
    once = _dump(tmp_db)
    reset(tmp_db)
    assert _dump(tmp_db) == once
    engine.reset_memory()
