"""Observation view: the one read layer every intelligence role uses (ARCHITECTURE.md §3.1).

``build_view(conn, as_of)`` returns, for every DMA, what is known **at the simulated time
``as_of``** — nothing later is ever visible:

- **Newest observation**: the ``dma_metric`` row with the greatest ``ts <= as_of``. On a
  ``ts`` tie the source precedence is ``scenario_* > upload > sample > generated``.
- **Effective flags**: that row's flags ∪ the flags of every ``dma_status`` row for the DMA
  with ``newest.ts <= ts <= as_of`` (Scenario C overlays). ``ok`` is dropped when any other
  flag is present. Status rows never change metric values or their timestamps.
- **Baseline**: up to 28 rows strictly before the newest observation whose flags are
  exactly ``["ok"]`` (billing batches, stale and estimated rows never enter it), with
  median + MAD of night flow, apparent loss, consumption and inflow.
  **History feeds the baseline only; classification uses the newest observation.**
- **Context** filtered to ``as_of``: sensor feeds, pressure events (started by ``as_of``),
  work orders (opened by ``as_of``), citizen reports in ``[as_of - window, as_of]``,
  critical sites, crews.

``ground_truth_tag`` (``metrics_eval``) is never read here (AGENTS.md §1).
The simulated time is a parameter: the engine (A-12) passes ``clock.as_of()``.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

BASELINE_ROWS = 28
REPORT_WINDOW_H = 6
BASELINE_FIELDS = ("night_flow_kl_h", "apparent_loss_kl", "metered_consumption_kl", "inflow_kl")


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def source_rank(source: str) -> int:
    """Tie-break on equal ts: scenario > upload > sample > generated (others lowest)."""
    if source.startswith("scenario_"):
        return 3
    return {"upload": 2, "sample": 1, "generated": 0}.get(source, -1)


@dataclass(frozen=True)
class MetricObs:
    ts: str
    source: str
    metered_consumption_kl: float
    night_flow_kl_h: float
    inflow_kl: float | None
    flags: tuple[str, ...]

    @property
    def apparent_loss_kl(self) -> float | None:
        return None if self.inflow_kl is None else self.inflow_kl - self.metered_consumption_kl

    def value(self, name: str) -> float | None:
        return self.apparent_loss_kl if name == "apparent_loss_kl" else getattr(self, name)


@dataclass(frozen=True)
class Stat:
    n: int
    median: float | None
    mad: float | None  # raw median absolute deviation (scale by 1.4826 for a robust sigma)


@dataclass
class DmaObservation:
    dma_id: str
    info: dict[str, Any]
    newest: MetricObs | None
    effective_flags: tuple[str, ...]
    status_since: str | None  # ts of the newest dma_status overlay applied, if any
    baseline_rows: list[MetricObs]
    baseline: dict[str, Stat]
    series: list[MetricObs]  # every row <= as_of (precedence-resolved per ts), oldest first
    sensors: list[dict[str, Any]] = field(default_factory=list)
    pressure_events: list[dict[str, Any]] = field(default_factory=list)
    work_orders: list[dict[str, Any]] = field(default_factory=list)
    reports: list[dict[str, Any]] = field(default_factory=list)
    critical_sites: list[dict[str, Any]] = field(default_factory=list)

    @property
    def degraded(self) -> bool:
        """True if the metrics are flagged stale/estimated or any sensor isn't live."""
        flagged = bool(set(self.effective_flags) & {"stale", "estimated", "interpolated"})
        return flagged or any(s["feed_status"] != "live" for s in self.sensors)


@dataclass
class ObservationView:
    as_of: datetime
    dmas: dict[str, DmaObservation]
    crews: list[dict[str, Any]]
    global_ingest_status: str | None
    report_window_h: int


def _stat(values: list[float]) -> Stat:
    if not values:
        return Stat(0, None, None)
    med = statistics.median(values)
    return Stat(len(values), med, statistics.median(abs(v - med) for v in values))


def _effective(row_flags: tuple[str, ...], status_flags: list[str]) -> tuple[str, ...]:
    merged = list(dict.fromkeys([*row_flags, *status_flags]))
    if len(merged) > 1 and "ok" in merged:
        merged.remove("ok")
    return tuple(merged)


def _metric_series(conn: sqlite3.Connection, dma_id: str, as_of_s: str, *,
                   include_holdout: bool = False) -> list[MetricObs]:
    """All metric rows <= as_of, one per ts (highest-precedence source wins), oldest first.

    ``source='holdout'`` rows are excluded by default: they exist only for the offline
    self-test (ARCH §16.2) and must never influence the production observation model. The
    offline harness passes ``include_holdout=True`` on its temporary database copy.
    """
    sql = ("SELECT ts, source, metered_consumption_kl, night_flow_kl_h, inflow_kl, flags FROM dma_metric "
           "WHERE dma_id = ?")
    if not include_holdout:
        sql += " AND source != 'holdout'"
    rows = conn.execute(sql, (dma_id,)).fetchall()
    as_of = parse_ts(as_of_s)
    best: dict[str, sqlite3.Row] = {}
    for r in rows:
        if parse_ts(r["ts"]) > as_of:  # compare parsed times: '+06:00' offsets are valid input
            continue
        cur = best.get(r["ts"])
        if cur is None or source_rank(r["source"]) > source_rank(cur["source"]):
            best[r["ts"]] = r
    return [MetricObs(r["ts"], r["source"], r["metered_consumption_kl"], r["night_flow_kl_h"], r["inflow_kl"],
                      tuple(json.loads(r["flags"]))) for _, r in sorted(best.items(), key=lambda kv: parse_ts(kv[0]))]


def _dicts(cur) -> list[dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def build_view(conn: sqlite3.Connection, as_of: datetime, *, report_window_h: int = REPORT_WINDOW_H,
               baseline_rows: int = BASELINE_ROWS, include_holdout: bool = False) -> ObservationView:
    """Build the observation view at simulated time ``as_of`` (timezone-aware).

    ``include_holdout`` is for the offline self-test only (ARCH §16.2); production always
    leaves the holdout rows out.
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware (UTC)")
    as_of_s = iso(as_of)
    window_start = iso(as_of - timedelta(hours=report_window_h))
    dmas: dict[str, DmaObservation] = {}
    for info in _dicts(conn.execute("SELECT * FROM dma ORDER BY dma_id")):
        dma_id = info["dma_id"]
        series = _metric_series(conn, dma_id, as_of_s, include_holdout=include_holdout)
        newest = series[-1] if series else None
        status_flags: list[str] = []
        status_since = None
        if newest is not None:
            for s in conn.execute("SELECT ts, flags FROM dma_status WHERE dma_id = ? ORDER BY ts", (dma_id,)):
                t = parse_ts(s["ts"])
                if parse_ts(newest.ts) <= t <= as_of:
                    status_flags.extend(json.loads(s["flags"]))
                    status_since = s["ts"]
        effective = _effective(newest.flags, status_flags) if newest else ()
        history = series[:-1] if newest else []
        base = [m for m in history if m.flags == ("ok",)][-baseline_rows:]
        stats = {f: _stat([v for m in base if (v := m.value(f)) is not None]) for f in BASELINE_FIELDS}
        dmas[dma_id] = DmaObservation(
            dma_id=dma_id, info=info, newest=newest, effective_flags=effective, status_since=status_since,
            baseline_rows=base, baseline=stats, series=series,
            sensors=_dicts(conn.execute("SELECT * FROM sensor_feed WHERE dma_id = ? ORDER BY sensor_id", (dma_id,))),
            pressure_events=[e for e in _dicts(conn.execute(
                "SELECT * FROM pressure_event WHERE dma_id = ? ORDER BY ts_start", (dma_id,)))
                if parse_ts(e["ts_start"]) <= as_of],
            work_orders=[w for w in _dicts(conn.execute(
                "SELECT * FROM work_order WHERE dma_id = ? ORDER BY opened_at", (dma_id,)))
                if parse_ts(w["opened_at"]) <= as_of],
            reports=[r for r in _dicts(conn.execute(
                "SELECT * FROM citizen_report WHERE dma_id = ? ORDER BY ts, report_id", (dma_id,)))
                if parse_ts(window_start) <= parse_ts(r["ts"]) <= as_of],
            critical_sites=_dicts(conn.execute("SELECT * FROM critical_site WHERE dma_id = ? ORDER BY site_id",
                                               (dma_id,))),
        )
    gis = conn.execute("SELECT value FROM system_state WHERE key = 'global_ingest_status'").fetchone()
    return ObservationView(
        as_of=as_of, dmas=dmas, crews=_dicts(conn.execute("SELECT * FROM crew ORDER BY crew_id")),
        global_ingest_status=gis[0] if gis else None, report_window_h=report_window_h)
