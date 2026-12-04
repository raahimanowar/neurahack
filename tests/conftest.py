"""Shared pytest fixtures (A-03; shared file, frozen at S0 — PLAN.md §2).

Fixtures
- ``data_dir``   Data_Pack root (env ``DATA_PACK_DIR`` in Docker, else the repo copy). Read-only.
- ``tmp_db``     fresh database file with the schema applied (function scope).
- ``seeded_db``  ``tmp_db`` + the A-10 seed (samples + baseline + cases). Skips until A-10 exists.
- ``client``     FastAPI TestClient on a fresh seeded DB. Skips until B-02 provides ``app.main``.

Every test runs with ``DB_PATH`` pointed at its own temp file and ``AS_OF`` at the
default simulated time, so tests never touch ``/var/lib/neurahack`` or each other.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.db.conn import connect, init_db

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AS_OF = "2025-12-01T18:00:00Z"


def _data_dir() -> Path:
    return Path(os.environ.get("DATA_PACK_DIR", ROOT / "Data_Pack" / "Data_Pack"))


@pytest.fixture(scope="session")
def data_dir() -> Path:
    d = _data_dir()
    if not (d / "samples").is_dir():
        pytest.skip(f"Data_Pack not found at {d} (set DATA_PACK_DIR)")
    return d


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point every test at its own DB file and the default simulated clock.

    The engine keeps the published snapshot **in memory** (AGENTS.md §3: the snapshot lives
    in the server process), so it must be cleared between tests too — otherwise a snapshot
    published by one test is served by the next one (e.g. /api/v1/queue would answer 200
    where the test expects the 503 "no snapshot yet" of a fresh server).
    """
    monkeypatch.setenv("DB_PATH", str(tmp_path / "neurahack.db"))
    monkeypatch.setenv("AS_OF", DEFAULT_AS_OF)
    monkeypatch.setenv("SEED_ON_START", "false")  # tests seed explicitly via seeded_db
    monkeypatch.setenv("DATA_PACK_DIR", str(_data_dir()))
    # B-02's clock reads DB_PATH on every call (bb62550), so the env above isolates it too.
    try:
        from app.engine import reset_memory
    except ImportError:  # pragma: no cover - the engine may not be merged yet
        pass
    else:
        reset_memory()
    yield
    try:
        from app.engine import reset_memory
    except ImportError:  # pragma: no cover
        pass
    else:
        reset_memory()


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A fresh DB at $DB_PATH with the schema applied."""
    conn = connect(tmp_path / "neurahack.db")
    init_db(conn)
    try:
        yield conn
    finally:
        conn.close()


def _optional(module: str, attr: str, owner_task: str):
    """Return module.attr, or skip the test if that code hasn't been built yet."""
    try:
        found = importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:  # a parent package doesn't exist yet
        found = False
    if not found:
        pytest.skip(f"{module} not available yet ({owner_task})")
    mod = importlib.import_module(module)
    if not hasattr(mod, attr):
        pytest.skip(f"{module}.{attr} not available yet ({owner_task})")
    return getattr(mod, attr)


def _seed_if_available() -> bool:
    try:
        from app.ingest.seed import seed_if_empty  # noqa: PLC0415 (A-10)
    except ImportError:
        return False
    seed_if_empty()
    return True


@pytest.fixture()
def master_db(tmp_db: sqlite3.Connection, data_dir: Path) -> sqlite3.Connection:
    """tmp_db with only the DMA master list loaded (enough to store any other entity)."""
    from app.ingest import ingest_file

    r = ingest_file(data_dir / "samples" / "dma_master.csv", "sample", conn=tmp_db)
    assert r.accepted == 8 and r.error is None, r
    return tmp_db


@pytest.fixture()
def seeded_db(tmp_db: sqlite3.Connection) -> sqlite3.Connection:
    """tmp_db after the full seed (samples + generated baseline + seed cases)."""
    seed = _optional("app.ingest.seed", "seed_if_empty", "A-10")
    seed()
    return tmp_db


@pytest.fixture()
def client(tmp_db: sqlite3.Connection):
    """A FastAPI TestClient on a fresh DB, seeded first when the A-10 seed exists."""
    _optional("fastapi.testclient", "TestClient", "B-01 requirements")
    app = _optional("app.main", "app", "B-02")
    from fastapi.testclient import TestClient

    _seed_if_available()
    with TestClient(app) as c:
        yield c
