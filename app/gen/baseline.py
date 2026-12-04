"""Synthetic baseline history (ARCHITECTURE.md §5.5; CONTEXT.md §12.8; TASKS.md A-09).

The pack has only 1–4 days of metrics per DMA, but the temporal role needs a
multi-week baseline. For each DMA we generate **28 daily rows ending the day before
its first real row**, anchored on that DMA's earliest normal (flags ``[ok]``) sample row:

- consumption: anchor × weekly cycle (±3 %, sine over the weekday) × N(1, 1 %)
- apparent loss: anchor loss × N(1, 5 %), never negative ("small and steady when nothing is wrong")
- inflow: consumption + loss
- night flow: anchor × N(1, 2 %), kept strictly below inflow / 24 (README invariant)
- flags ``["ok"]``, ``source="generated"``, ``generator_version`` set

Deterministic: each DMA has its own ``random.Random(f"{seed}:{dma_id}")``, so output is
identical on every run and independent of DMA order. Original rows are never touched;
generated rows only fill dates *before* the real data. Documented in docs/DATA_NOTE.md (A-25).
"""

from __future__ import annotations

import json
import math
import random
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from app.contracts import IngestResult

GENERATOR_VERSION = "baseline-1.0"
DAYS = 28
SEED = 42
WEEKLY_AMPLITUDE = 0.03
CONSUMPTION_NOISE = 0.01
LOSS_NOISE = 0.05
NIGHT_FLOW_NOISE = 0.02
NIGHT_FLOW_CAP = 0.95  # night flow ≤ 95 % of average hourly inflow, so always < inflow/24


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _fmt(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_baseline(anchors: dict[str, dict[str, Any]], *, days: int = DAYS, seed: int = SEED) -> list[dict]:
    """Generate baseline rows from one anchor row per DMA.

    ``anchors[dma_id]`` needs ``ts``, ``metered_consumption_kl``, ``inflow_kl``, ``night_flow_kl_h``.
    Returns dma_metric records (oldest first per DMA), ready for validate + upsert.
    """
    out: list[dict] = []
    for dma_id in sorted(anchors):
        a = anchors[dma_id]
        rng = random.Random(f"{seed}:{dma_id}")
        first = _parse(a["ts"])
        c0, i0, nf0 = float(a["metered_consumption_kl"]), float(a["inflow_kl"]), float(a["night_flow_kl_h"])
        loss0 = max(i0 - c0, 0.0)
        for back in range(days, 0, -1):
            day = first - timedelta(days=back)
            weekly = 1 + WEEKLY_AMPLITUDE * math.sin(2 * math.pi * day.weekday() / 7)
            cons = c0 * weekly * rng.gauss(1, CONSUMPTION_NOISE)
            loss = max(loss0 * rng.gauss(1, LOSS_NOISE), 0.0)
            inflow = cons + loss
            nf = min(nf0 * rng.gauss(1, NIGHT_FLOW_NOISE), NIGHT_FLOW_CAP * inflow / 24)
            out.append({"_row": len(out) + 1, "dma_id": dma_id, "ts": _fmt(day),
                        "metered_consumption_kl": round(cons, 1), "night_flow_kl_h": round(nf, 2),
                        "inflow_kl": round(inflow, 1), "flags": ["ok"], "source": "generated",
                        "generator_version": GENERATOR_VERSION})
    return out


def anchors_from_db(conn: sqlite3.Connection, warnings: list[str] | None = None) -> dict[str, dict]:
    """Earliest normal (flags == ["ok"]) real row per DMA from the stored sample/upload metrics."""
    anchors: dict[str, dict] = {}
    rows = conn.execute(
        "SELECT dma_id, ts, metered_consumption_kl, inflow_kl, night_flow_kl_h, flags FROM dma_metric "
        "WHERE source IN ('sample', 'upload') ORDER BY dma_id, ts").fetchall()
    for r in rows:
        if r["dma_id"] in anchors or json.loads(r["flags"]) != ["ok"] or r["inflow_kl"] is None:
            continue
        anchors[r["dma_id"]] = dict(r)
    if warnings is not None:
        missing = [d for (d,) in conn.execute("SELECT dma_id FROM dma ORDER BY dma_id") if d not in anchors]
        for d in missing:
            warnings.append(f"{d}: no normal real metric row to anchor a baseline on; skipped")
    return anchors


def store_baseline(conn: sqlite3.Connection) -> IngestResult:
    """Generate the baseline for every DMA with real data and store it (idempotent).

    Goes through the same validate + upsert path as file ingest, inside one savepoint,
    and records an ``ingest_run`` with file ``generated:<version>``.
    """
    from app.ingest import _now, _record_rejects  # shared bookkeeping (same package owner)
    from app.ingest.loaders import data_pack_dir
    from app.ingest.upsert import upsert
    from app.ingest.validate import validate

    result = IngestResult(file=f"generated:{GENERATOR_VERSION}", entity="dma_metrics", source="generated")
    result.run_id = conn.execute(
        "INSERT INTO ingest_run(file, entity, source, started_at) VALUES (?,?,?,?)",
        (result.file, result.entity, result.source, _now())).lastrowid
    anchors = anchors_from_db(conn, result.warnings)
    records = generate_baseline(anchors)
    known = {d for (d,) in conn.execute("SELECT dma_id FROM dma")}
    v = validate({"dma_metric": records}, known, str(data_pack_dir() / "schemas"))
    conn.execute("SAVEPOINT store_baseline")
    try:
        up = upsert(conn, v.valid, "generated", result.run_id)
        rejects = v.rejects + up.rejects
        _record_rejects(conn, result.run_id, "dma_metrics", result.file, rejects)
        conn.execute("RELEASE store_baseline")
    except Exception as e:
        conn.execute("ROLLBACK TO store_baseline")
        conn.execute("RELEASE store_baseline")
        result.error = f"baseline generation failed, nothing stored: {type(e).__name__}: {e}"
        rejects, up = [], None
    if up is not None:
        result.accepted, result.unchanged = up.accepted, up.unchanged
        result.warnings.extend(up.warnings)
    result.rejects = [r for _, r, _ in rejects]
    result.rejected = len(result.rejects)
    result.warnings.append(f"baseline {GENERATOR_VERSION}: {len(anchors)} DMA(s) × {DAYS} days = {len(records)} rows")
    conn.execute(
        "UPDATE ingest_run SET finished_at=?, accepted=?, unchanged=?, rejected=?, warnings=?, error=? WHERE id=?",
        (_now(), result.accepted, result.unchanged, result.rejected,
         json.dumps(result.warnings, ensure_ascii=False), result.error, result.run_id))
    return result
