"""Simulated clock (PLAN.md §3.2, ARCHITECTURE.md §3.2).

Domain logic never calls wall-clock time. The value is persisted in the
`system_state` table so it survives a restart, and it only moves forward except
on `reset()`.

The DB path is read from the environment on every call, not captured at import.
All functions accept an optional open connection: when given, they use it and
never commit (so they can join an ingest transaction). Without one they open
and close their own connection via `app.db.conn`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from sqlite3 import Connection

from app.db import conn as db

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
    from app.config import AS_OF_RAW

    try:
        return _parse(AS_OF_RAW)
    except ValueError:
        return _parse(_FALLBACK)


def _read(conn: Connection) -> str | None:
    row = conn.execute("SELECT value FROM system_state WHERE key = ?", (_KEY,)).fetchone()
    return row[0] if row else None


def _write(conn: Connection, value: str) -> None:
    conn.execute(
        "INSERT INTO system_state(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_KEY, value),
    )


def as_of(conn: Connection | None = None) -> datetime:
    """Return the persisted simulated clock, or the configured default."""
    if conn is not None:
        raw = _read(conn)
    else:
        own = db.connect()
        try:
            raw = _read(own)
        finally:
            own.close()
    return _parse(raw) if raw else default()


def advance_to(ts: datetime, conn: Connection | None = None) -> bool:
    """Move the clock forward only; return True when it actually changed."""
    target = _parse(ts.isoformat())
    if target <= as_of(conn):
        return False
    stored = target.isoformat().replace("+00:00", "Z")
    if conn is not None:
        _write(conn, stored)  # caller owns the transaction; no commit here
    else:
        own = db.connect()
        try:
            _write(own, stored)
        finally:
            own.close()  # autocommit connection: the write is already durable
    return True


def reset(conn: Connection | None = None) -> None:
    """Forget the persisted clock, returning to the configured default."""
    statement = "DELETE FROM system_state WHERE key = ?"
    if conn is not None:
        conn.execute(statement, (_KEY,))
    else:
        own = db.connect()
        try:
            own.execute(statement, (_KEY,))
        finally:
            own.close()
