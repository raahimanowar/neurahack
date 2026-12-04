"""Seed and reset (ARCHITECTURE.md §5.1, §14.3; PLAN.md §3.1; TASKS.md A-10).

``seed_if_empty()`` loads the baseline world exactly once, **all or nothing**:

1. every ``samples/`` file in dependency order (masters first) through ``ingest_file``,
   ``source='sample'`` (``invalid_ingest.csv`` and ``holdout_injection.csv`` are never seeded);
   ``dma_boundaries.geojson`` fills ``dma.geom_json`` for the DMAs it covers
2. the generated 28-day baseline (A-09, ``source='generated'``)
3. ``CASE-<wo_id>`` for every open work order via B-05 ``seed_cases`` (ARCH §8.2)
4. a ``seed.completed`` log line with per-entity counts

``reset()`` returns to that exact state: it clears every data table (and SQLite's
autoincrement counters), resets the simulated clock, re-seeds and recomputes the queue.
The startup sequence (ARCH §14.3: schema → token check → seed → clock → recompute) lives
in B's ``app/main.py`` and calls these functions.
"""

from __future__ import annotations

import sqlite3

from app.db.conn import connect, init_db
from app.ingest import ingest_file
from app.ingest.loaders import data_pack_dir
from app.logging import get_logger

log = get_logger("app.ingest.seed")

SEED_VERSION = "seed-1.0"
# Masters first so every foreign key exists before it's referenced.
SEED_FILES = (
    "dma_master.csv", "landmark_gazetteer.csv", "critical_sites.csv", "crews.csv", "work_orders.csv",
    "pressure_events.csv", "dma_metrics.csv", "citizen_reports.csv", "dma_boundaries.geojson",
)
# Child tables before parents (foreign keys are ON).
DATA_TABLES = (
    "case_audit", "cases", "fusion_event", "queue_snapshot", "metrics_eval", "citizen_report",
    "dma_status", "dma_metric",          # both reference ingest_run(id)
    "ingest_reject", "ingest_run",
    "sensor_feed", "pressure_event", "work_order", "critical_site", "crew", "landmark", "dma", "system_state",
)


class SeedError(RuntimeError):
    """A seed file was rejected or failed; nothing was stored."""


def is_seeded(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM dma LIMIT 1").fetchone() is not None


def _seed(conn: sqlite3.Connection) -> dict[str, int]:
    from app.cases.service import seed_cases  # B-05
    from app.gen.baseline import store_baseline

    counts: dict[str, int] = {}
    samples = data_pack_dir() / "samples"
    for name in SEED_FILES:
        r = ingest_file(samples / name, "sample", conn=conn)
        if r.error or r.rejected:
            raise SeedError(f"{name}: {r.error or f'{r.rejected} row(s) rejected'}")
        counts[r.entity] = r.accepted
    base = store_baseline(conn)
    if base.error or base.rejected:
        raise SeedError(f"baseline: {base.error or f'{base.rejected} row(s) rejected'}")
    counts["generated_baseline"] = base.accepted
    counts["cases"] = seed_cases(conn)
    conn.execute("INSERT INTO system_state(key, value) VALUES ('seed_version', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (SEED_VERSION,))
    return counts


def seed_if_empty(conn: sqlite3.Connection | None = None) -> bool:
    """Seed an empty database (all or nothing). Returns False if it was already seeded."""
    own = conn is None
    if own:
        conn = connect()
    try:
        init_db(conn)
        if is_seeded(conn):
            return False
        conn.execute("SAVEPOINT seed")
        try:
            counts = _seed(conn)
            conn.execute("RELEASE seed")
        except Exception:
            conn.execute("ROLLBACK TO seed")
            conn.execute("RELEASE seed")
            log.exception("seed failed; nothing stored", extra={"event": "seed.failed"})
            raise
        summary = ", ".join(f"{k}={v}" for k, v in counts.items())
        log.info(f"seed {SEED_VERSION} completed: {summary}", extra={"event": "seed.completed"})
        return True
    finally:
        if own:
            conn.close()


def clear(conn: sqlite3.Connection) -> None:
    """Delete every data row and the autoincrement counters (schema stays)."""
    for t in DATA_TABLES:
        conn.execute(f"DELETE FROM {t}")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'").fetchone():
        conn.execute("DELETE FROM sqlite_sequence")


def reset(conn: sqlite3.Connection | None = None) -> None:
    """Back to the freshly seeded state: clear, clock to AS_OF, re-seed, recompute the queue."""
    import app.engine as engine
    from app.clock import reset as clock_reset

    own = conn is None
    if own:
        conn = connect()
    try:
        init_db(conn)
        conn.execute("SAVEPOINT reset")
        try:
            clear(conn)
            clock_reset(conn)
            conn.execute("RELEASE reset")
        except Exception:
            conn.execute("ROLLBACK TO reset")
            conn.execute("RELEASE reset")
            raise
        # init_db (executescript) commits any open transaction, so it must run outside the savepoint.
        seed_if_empty(conn)  # re-applies schema_version via init_db, then seeds
        engine.reset_memory()
        engine.recompute("reset", conn=conn)
        log.info("reset to the seeded baseline completed", extra={"event": "reset.completed"})
    finally:
        if own:
            conn.close()
