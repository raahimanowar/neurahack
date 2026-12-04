"""Bridge from the platform (Track B) to Track A's engine, seed and replays.

PLAN.md §3.1 defines what A provides (``app.engine``, ``app.ingest.seed``,
``app.ingest.scenarios``). Those modules land in ``main`` at different sync
points, so every call here resolves the module at call time and degrades
cleanly when it is not there yet:

- ``snapshot()`` serves a dev fixture when ``ENGINE_FIXTURE`` is set (PLAN.md
  §3.4), else the engine's in-memory snapshot, else ``None`` (routes answer 503).
- ``recompute()`` never raises into a request: a failing engine is logged and the
  last good snapshot stays served.

Routes and the startup sequence use only this module, never ``app.engine``
directly, so the API keeps working on any merge state of the two tracks.
"""

from __future__ import annotations

import importlib
import sqlite3
from types import ModuleType

from app import fixtures
from app.contracts import DmaDetail, QueueSnapshot
from app.logging import get_logger

log = get_logger("app.runtime")

ENGINE = "app.engine"
SEED = "app.ingest.seed"
SCENARIOS = "app.ingest.scenarios"


def optional_module(name: str) -> ModuleType | None:
    """Import a Track A module, or return None when it is not merged yet."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name and (name == exc.name or name.startswith(exc.name + ".")):
            return None  # the module itself is not in this checkout yet
        log.error(f"{name} failed to import: missing {exc.name}",
                  extra={"event": "runtime.module_unavailable"})
        return None
    except ImportError as exc:
        log.error(f"{name} failed to import: {type(exc).__name__}",
                  extra={"event": "runtime.module_unavailable"})
        return None


def engine_available() -> bool:
    return optional_module(ENGINE) is not None


def snapshot() -> QueueSnapshot | None:
    """Dev fixture (if selected) → engine snapshot → None."""
    fixture = fixtures.current()
    if fixture is not None:
        return fixture
    engine = optional_module(ENGINE)
    return engine.current() if engine is not None else None


def detail(dma_id: str) -> DmaDetail | None:
    """Precomputed per-DMA detail from the engine's memory (None if unavailable)."""
    if fixtures.current() is not None:
        return None  # fixtures carry no detail; the route builds a stub
    engine = optional_module(ENGINE)
    return engine.dma_detail(dma_id) if engine is not None else None


def recompute(reason: str, conn: sqlite3.Connection | None = None) -> QueueSnapshot | None:
    """Rebuild the snapshot and open top-3 auto-cases; never raises.

    Auto-cases (ARCHITECTURE.md §8.2) change case summaries, so a recompute that
    opened one runs once more to publish the fresh case in the per-DMA detail.
    """
    engine = optional_module(ENGINE)
    if engine is None:
        return snapshot()
    try:
        snap = engine.recompute(reason, conn=conn) if conn is not None else engine.recompute(reason)
        if _open_auto_cases(snap, conn):
            snap = engine.recompute(f"{reason}:auto_case", conn=conn) if conn is not None \
                else engine.recompute(f"{reason}:auto_case")
        return snap
    except Exception as exc:  # the last good snapshot keeps being served
        log.error(f"recompute failed ({reason}): {type(exc).__name__}",
                  extra={"event": "recompute.failed"})
        return snapshot()


def _open_auto_cases(snap: QueueSnapshot, conn: sqlite3.Connection | None) -> list[str]:
    from app.cases.service import ensure_auto_cases
    from app.db import conn as db

    if snap.mode != "normal":
        return []  # never open cases from the fallback ranker
    own = conn is None
    target = db.connect() if own else conn
    try:
        return ensure_auto_cases(target, snap)
    except sqlite3.Error as exc:
        log.error(f"auto-case creation failed: {type(exc).__name__}",
                  extra={"event": "case.auto_failed"})
        return []
    finally:
        if own:
            target.close()


def seed_if_empty(conn: sqlite3.Connection) -> bool | None:
    """Run A-10's seed; None when the seed module is not merged yet."""
    seed = optional_module(SEED)
    if seed is None:
        log.warning("seed module not available; database left empty",
                    extra={"event": "seed.unavailable"})
        return None
    return seed.seed_if_empty(conn)


def reset() -> bool:
    """Drop, re-seed, clock back to AS_OF and recompute (A-10). False if unavailable."""
    seed = optional_module(SEED)
    if seed is None:
        return False
    seed.reset()
    recompute("reset")
    return True


def replay(scenario_id: str):
    """Apply one scenario (A-21) and recompute; None when replays are not merged yet."""
    scenarios = optional_module(SCENARIOS)
    if scenarios is None:
        return None
    result = scenarios.replay(scenario_id)
    recompute(f"replay:{scenario_id}")
    return result
