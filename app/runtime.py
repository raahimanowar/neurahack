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


_json_cache: dict[str, tuple[object, bytes]] = {}


def as_json(key: str, model) -> bytes:
    """JSON bytes of an immutable snapshot/detail object, serialised once per object.

    The snapshot is replaced (never mutated) on recompute, so object identity is the
    cache key: the hot read path (`/queue`, `/dma/{id}`, ARCHITECTURE.md §13) then
    costs a dict lookup instead of a full model dump per request.
    """
    cached = _json_cache.get(key)
    if cached is not None and cached[0] is model:
        return cached[1]
    data = model.model_dump_json().encode("utf-8")
    _json_cache[key] = (model, data)
    return data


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


def replay(scenario_id: str) -> dict | None:
    """Apply one scenario (A-21) and recompute; None when replays are not merged yet.

    Returns one stable shape for the route and the UI, whichever result type the
    scenario module returns (the `ReplayResult` contract or A's dataclass):
    scenario, as_of_before, as_of_after, clock_advanced, unchanged_only, files,
    accepted, unchanged, rejected, warnings, errors, ok.
    """
    scenarios = optional_module(SCENARIOS)
    if scenarios is None:
        return None
    from app import clock

    before = clock.as_of()
    try:
        result = scenarios.replay(scenario_id, recompute=False)
    except TypeError:  # older signature without the recompute keyword
        result = scenarios.replay(scenario_id)
    recompute(f"replay:{scenario_id}")
    return _replay_payload(result, before, clock.as_of())


def _replay_payload(result, before, after) -> dict:
    if hasattr(result, "model_dump"):
        raw = result.model_dump(mode="json")
    elif hasattr(result, "as_dict"):
        raw = result.as_dict()
    else:
        raw = dict(result)
    files = raw.get("files") or []
    per_file = [f for f in files if isinstance(f, dict)]

    def total(key: str) -> int:
        if per_file:  # per-file counts are the source; the top-level field may be left at 0
            return sum(int(f.get(key) or 0) for f in per_file)
        return int(raw.get(key) or 0)

    accepted, unchanged, rejected = total("accepted"), total("unchanged"), total("rejected")
    warnings = list(raw.get("warnings") or [w for f in per_file for w in f.get("warnings") or []])
    errors = list(raw.get("errors") or [f["error"] for f in per_file if f.get("error")])
    iso = lambda ts: ts.isoformat().replace("+00:00", "Z")  # noqa: E731
    return {
        "scenario": raw.get("scenario"),
        "as_of_before": iso(before),
        "as_of_after": iso(after),
        "clock_advanced": after > before,
        "unchanged_only": bool(raw.get("unchanged_only", accepted == 0 and rejected == 0 and not errors)),
        "files": [f.get("file") if isinstance(f, dict) else f for f in files],
        "accepted": accepted, "unchanged": unchanged, "rejected": rejected,
        "warnings": warnings, "errors": errors, "ok": not errors,
    }
