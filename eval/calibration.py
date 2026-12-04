"""Calibration check for ARCHITECTURE.md §6.6 (A-17; extended by A-24 into eval/RESULTS.md).

Seeds a fresh temporary database per case, replays the scenario files, recomputes at the
scenario's simulated time and prints priority / confidence / rank / patterns / fusion trace.
Never touches the live database (``DB_PATH`` is ignored; a temp file is used).

    python -m eval.calibration
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.contracts import FusedAssessment

SCEN = {
    "a": (["scenario_a_billing_spike/dma_metrics_overlay.csv"], "2025-12-02T00:00:00Z"),
    "b": (["scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b_report_flood/dma_metrics_overlay.csv"],
          "2025-12-01T18:00:00Z"),
    "c": (["scenario_c_stale_pressure/pressure_feed_status.json"], "2025-12-01T18:00:00Z"),
    "d": (["scenario_d_combined_stress/dma_metrics_overlay.csv"], "2025-12-03T00:00:00Z"),
    "e": (["scenario_e_case_closure/work_order_update.json", "scenario_e_case_closure/dma_metrics_normalize.csv"],
          "2025-12-02T00:00:00Z"),
}
# (case label, scenarios applied in order, DMA to report)
CASES = [
    ("Fresh MDP-007", [], "DMA-MDP-007"),
    ("Fresh GUL-014", [], "DMA-GUL-014"),
    ("B DHN-003", ["b"], "DMA-DHN-003"),
    ("C GUL-014", ["c"], "DMA-GUL-014"),
    ("C MDP-007", ["c"], "DMA-MDP-007"),
    ("A JTR-002", ["a"], "DMA-JTR-002"),
    ("D MDP-007", ["d"], "DMA-MDP-007"),
    ("E GUL-014", ["e"], "DMA-GUL-014"),
]


@dataclass
class Row:
    case: str
    dma_id: str
    rank: int | None
    priority: float
    confidence: float
    label: str
    review: bool
    pattern: list[str]
    trace: list[str]
    caveats: list[str]
    snapshot_items: int


def _world(tmp: Path, scenarios: list[str]) -> tuple[sqlite3.Connection, datetime]:
    from app.db.conn import connect, init_db
    from app.ingest import ingest_file
    from app.ingest.loaders import data_pack_dir
    from app.ingest.seed import seed_if_empty

    conn = connect(tmp / "calibration.db")
    init_db(conn)
    seed_if_empty(conn)
    as_of = "2025-12-01T18:00:00Z"
    for sid in scenarios:
        files, at = SCEN[sid]
        for rel in files:
            ingest_file(data_pack_dir() / "scenarios" / rel, f"scenario_{sid}", conn=conn)
        as_of = max(as_of, at)
    return conn, datetime.fromisoformat(as_of.replace("Z", "+00:00"))


def measure() -> list[Row]:
    """Run every §6.6 case on its own fresh temporary database."""
    import app.engine as engine

    rows: list[Row] = []
    old = os.environ.get("DB_PATH")
    try:
        for label, scenarios, dma in CASES:
            with tempfile.TemporaryDirectory() as d:
                os.environ["DB_PATH"] = str(Path(d) / "calibration.db")  # anything opening its own conn stays here
                conn, as_of = _world(Path(d), scenarios)
                engine.reset_memory()
                snap = engine.recompute("calibration", conn=conn, as_of=as_of, disabled=set())
                a: FusedAssessment = next(x for x in [*snap.items, *snap.unranked] if x.dma_id == dma)
                rows.append(Row(label, dma, a.rank, a.priority, a.confidence, a.confidence_label, a.review_required,
                                a.pattern, a.fusion_trace, a.caveats, len(snap.items)))
                conn.close()
        engine.reset_memory()
    finally:
        if old is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = old
    return rows


def table(rows: list[Row]) -> str:
    out = [f"{'case':16} {'rank':>4} {'priority':>8} {'conf':>5} {'label':7} {'review':6} {'trace':18} pattern",
           "-" * 110]
    for r in rows:
        out.append(f"{r.case:16} {str(r.rank) if r.rank else '—':>4} {r.priority:8.3f} {r.confidence:5.2f} {r.label:7} "
                   f"{str(r.review):6} {','.join(r.trace):18} {','.join(r.pattern)}")
    return "\n".join(out)


if __name__ == "__main__":
    print(table(measure()))
