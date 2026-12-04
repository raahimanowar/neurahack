"""Simulated clock (PLAN.md §3.2, ARCHITECTURE.md §3.2).

Domain logic never calls wall-clock time. The value is persisted in the
`system_state` table so it survives a restart, and it only moves forward except
on `reset()`.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.config import AS_OF_RAW, DB_PATH

_DB_PATH = Path(DB_PATH)
_KEY = "as_of"
_FALLBACK = "2025-12-01T18:00:00Z"


def _parse(value: str) -> datetime:
    """Parse a UTC ISO-8601 string into an aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def default() -> datetime:
    """Return the configured AS_OF default, falling back if it is malformed."""
    try:
        return _parse(AS_OF_RAW)
    except ValueError:
        return _parse(_FALLBACK)


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS system_state "
        "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    conn.commit()
    return conn


def as_of() -> datetime:
    """Return the persisted simulated clock, or the configured default."""
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT value FROM system_state WHERE key = ?", (_KEY,)
        ).fetchone()
    return _parse(row[0]) if row else default()


def advance_to(ts: datetime) -> bool:
    """Move the clock forward only; return True when it actually changed."""
    target = _parse(ts.isoformat())
    current = as_of()
    if target <= current:
        return False
    stored = target.isoformat().replace("+00:00", "Z")
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO system_state(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_KEY, stored),
        )
    return True


def reset() -> None:
    """Forget the persisted clock, returning to the configured default."""
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM system_state WHERE key = ?", (_KEY,))
