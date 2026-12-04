"""SQLite connection helpers (ARCHITECTURE.md §9).

Every connection gets WAL journaling, foreign keys, a busy timeout and ``sqlite3.Row``
rows. ``init_db`` applies ``schema.sql``, which is idempotent, so it can run on every start.

Concurrency model (ARCHITECTURE.md §1, §4): one uvicorn worker, routes run blocking
work in a thread pool, so open a connection per unit of work with :func:`connect`
(or use :func:`session`) instead of sharing one connection across threads.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = "1"
DEFAULT_DB_PATH = "/var/lib/neurahack/neurahack.db"


def db_path() -> str:
    """Database file path from env ``DB_PATH`` (set in docker-compose), else the default."""
    return os.environ.get("DB_PATH", DEFAULT_DB_PATH)


def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """Open a connection with the project's pragmas applied."""
    target = str(path) if path is not None else db_path()
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=3.0, isolation_level=None)  # autocommit; use session()
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 3000")
    conn.execute("PRAGMA journal_mode = WAL")  # stays "memory" for :memory: databases
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Apply schema.sql (idempotent) and record the schema version."""
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO system_state(key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )


@contextmanager
def session(path: str | os.PathLike | None = None) -> Iterator[sqlite3.Connection]:
    """A connection with one transaction: commit on success, roll back on error, always close.

    Note: ``executescript`` (used by :func:`init_db`) commits any open transaction itself,
    so work done before it inside the same session is already committed.
    """
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r["name"] for r in rows if not r["name"].startswith("sqlite_")}
