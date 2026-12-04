"""Scenario replays A–E (ARCHITECTURE.md §3.5, §5.1, §8.2; TASKS.md A-21).

A replay is **additive and idempotent** (ARCH §3.5):

- every file of the scenario goes through :func:`app.ingest.ingest_file` with
  ``source='scenario_<x>'``, so re-applying a scenario reports ``unchanged`` and inserts
  nothing (no duplicate rows, no duplicate audit rows, no rejects);
- the simulated clock advances to ``max(as_of, scenario_as_of)`` — the clock only ever
  moves forward (ARCH §3.2);
- B and C touch different entities, so ``reset → B → C`` and ``reset → C → B`` produce
  the same snapshot.

Scenario map (ARCH §3.5):

===== ========================== ==================== =============================================
Key   Folder                     scenario_as_of        Effect
===== ========================== ==================== =============================================
A     scenario_a_billing_spike   2025-12-02T00:00Z     JTR-002 billing row becomes effective
B     scenario_b_report_flood    2025-12-01T18:00Z     10 reports + a flat metric row for DHN-003
C     scenario_c_stale_pressure  2025-12-01T18:00Z     stale/offline feeds + flag-only overlays
D     scenario_d_combined_stress 2025-12-03T00:00Z     MDP-007 multi-cause rows effective
E     scenario_e_case_closure    2025-12-02T00:00Z     WO-8831 closed via system:wo_sync + normalize row
===== ========================== ==================== =============================================

Scenario C is **flag-only**: it never fabricates metric values and never changes a metric
``ts`` (ARCH §5.2). The WO update of Scenario E is merged by ``wo_id`` through the normal
upsert path, which calls B-05's ``sync_work_order`` — that is what closes
``CASE-WO-8831`` as ``system:wo_sync`` while preserving the case owner.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.contracts import IngestResult
from app.ingest import ingest_file
from app.ingest.loaders import data_pack_dir
from app.logging import get_logger

log = get_logger("app.ingest.scenarios")


@dataclass(frozen=True)
class Scenario:
    """One replayable scenario."""

    key: str                       # "a".."e"
    folder: str                    # folder under Data_Pack/scenarios/
    as_of: str                     # the clock target (ARCH §3.5 table)
    files: tuple[str, ...]         # files ingested, in order
    note: str = ""


SCENARIOS: dict[str, Scenario] = {
    "a": Scenario("a", "scenario_a_billing_spike", "2025-12-02T00:00:00Z",
                  ("dma_metrics_overlay.csv",),
                  "JTR-002 billing batch: an artifact, never ranked as a leak"),
    "b": Scenario("b", "scenario_b_report_flood", "2025-12-01T18:00:00Z",
                  ("dma_metrics_overlay.csv", "citizen_reports_burst.csv"),
                  "10 citizen reports on DHN-003 (6 unique after dedup)"),
    "c": Scenario("c", "scenario_c_stale_pressure", "2025-12-01T18:00:00Z",
                  ("pressure_feed_status.json",),
                  "stale / offline pressure feeds; flag-only overlays, no metric values"),
    "d": Scenario("d", "scenario_d_combined_stress", "2025-12-03T00:00:00Z",
                  ("dma_metrics_overlay.csv",),
                  "MDP-007 demand surge + suspected loss (multi_cause)"),
    "e": Scenario("e", "scenario_e_case_closure", "2025-12-02T00:00:00Z",
                  ("dma_metrics_normalize.csv", "work_order_update.json"),
                  "WO-8831 closed via system:wo_sync; GUL-014 normalize row"),
}


@dataclass
class ReplayResult:
    """What one replay did (returned by the route and the CLI)."""

    scenario: str
    as_of: str
    clock_advanced: bool = False
    files: list[str] = field(default_factory=list)
    accepted: int = 0
    unchanged: int = 0
    rejected: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict:
        return {
            "scenario": self.scenario, "as_of": self.as_of, "clock_advanced": self.clock_advanced,
            "files": self.files, "accepted": self.accepted, "unchanged": self.unchanged,
            "rejected": self.rejected, "warnings": self.warnings, "errors": self.errors,
            "ok": self.ok,
        }


def scenario_dir(key: str) -> Path:
    """The scenario's folder inside the Data_Pack."""
    s = SCENARIOS[key]
    return data_pack_dir() / "scenarios" / s.folder


def list_scenarios() -> list[dict]:
    """The scenario catalogue (for the API and the UI)."""
    return [{"key": k, "folder": s.folder, "as_of": s.as_of, "files": list(s.files), "note": s.note}
            for k, s in SCENARIOS.items()]


def _advance_clock(conn: sqlite3.Connection, target: str) -> bool:
    """Move the simulated clock to ``target`` (forward only, ARCH §3.2)."""
    from app.clock import advance_to

    ts = datetime.fromisoformat(target.replace("Z", "+00:00"))
    moved = advance_to(ts, conn)
    if moved:
        log.info(f"clock advanced to {target}", extra={"event": "clock.advanced", "as_of": target})
    return moved


def replay(key: str, conn: sqlite3.Connection | None = None, *, recompute: bool = True,
           reason: str = "scenario") -> ReplayResult:
    """Replay one scenario (A–E). Idempotent: a second run changes nothing.

    The whole replay happens in one transaction so a failure leaves the database as it was.
    The clock advances **after** the data is written (ARCH §3.5: the clock moves to
    ``max(as_of, scenario_as_of)``).
    """
    s = SCENARIOS.get(key.lower())
    if s is None:
        raise ValueError(f"unknown scenario {key!r}; expected one of {', '.join(SCENARIOS)}")

    own = conn is None
    if own:
        from app.db.conn import connect, init_db

        conn = connect()
        init_db(conn)
    result = ReplayResult(scenario=s.key, as_of=s.as_of)
    try:
        conn.execute("SAVEPOINT scenario_replay")
        try:
            for name in s.files:
                path = scenario_dir(s.key) / name
                if not path.exists():
                    result.errors.append(f"{name}: missing in {s.folder}")
                    continue
                r: IngestResult = ingest_file(path, f"scenario_{s.key}", conn=conn)
                result.files.append(r.file)
                result.accepted += r.accepted
                result.unchanged += r.unchanged
                result.rejected += r.rejected
                result.warnings.extend(r.warnings)
                if r.error:
                    result.errors.append(f"{name}: {r.error}")
            result.clock_advanced = _advance_clock(conn, s.as_of)
            conn.execute("RELEASE scenario_replay")
        except Exception as e:
            conn.execute("ROLLBACK TO scenario_replay")
            conn.execute("RELEASE scenario_replay")
            result.errors.append(f"replay failed, nothing stored: {type(e).__name__}: {e}")
            log.exception(f"scenario {s.key} failed; nothing stored", extra={"event": "scenario.replay_failed"})
            return result
        if recompute:
            import app.engine as engine

            engine.recompute(f"{reason}:{s.key}", conn=conn)
        log.info(f"scenario {s.key} replayed: accepted {result.accepted}, unchanged {result.unchanged}, "
                 f"rejected {result.rejected}", extra={"event": "scenario.replayed", "scenario": s.key})
    finally:
        if own:
            conn.close()
    return result
