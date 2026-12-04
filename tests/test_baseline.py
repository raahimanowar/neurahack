"""A-09: baseline generator (ARCHITECTURE.md §5.5; TASKS.md A-09)."""

from __future__ import annotations

import hashlib
import json
import statistics
from collections import defaultdict
from datetime import datetime, timedelta

import pytest

from app.gen.baseline import DAYS, GENERATOR_VERSION, anchors_from_db, generate_baseline, store_baseline
from app.ingest import ingest_file

SAMPLES = ["landmark_gazetteer.csv", "work_orders.csv", "pressure_events.csv", "dma_metrics.csv"]


def _digest(records) -> str:
    return hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()


def _dt(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@pytest.fixture()
def sample_db(master_db, data_dir):
    for f in SAMPLES:
        assert ingest_file(data_dir / "samples" / f, "sample", conn=master_db).rejected == 0
    return master_db


def _by_dma(records):
    out = defaultdict(list)
    for r in records:
        out[r["dma_id"]].append(r)
    return out


# ------------------------------------------------------------------ pure generator
def test_baseline_28_days_per_dma_ending_before_first_real_row(sample_db):
    anchors = anchors_from_db(sample_db)
    assert len(anchors) == 8
    recs = generate_baseline(anchors)
    assert len(recs) == 8 * DAYS
    for dma_id, rows in _by_dma(recs).items():
        first_real = _dt(anchors[dma_id]["ts"])
        days = [_dt(r["ts"]) for r in rows]
        assert len(days) == DAYS
        assert days[-1] == first_real - timedelta(days=1)          # ends the day before the real data
        assert days[0] == first_real - timedelta(days=DAYS)
        assert all(b - a == timedelta(days=1) for a, b in zip(days, days[1:]))  # contiguous, daily
    assert {r["source"] for r in recs} == {"generated"}
    assert {r["generator_version"] for r in recs} == {GENERATOR_VERSION}
    assert all(r["flags"] == ["ok"] for r in recs)


def test_baseline_deterministic_and_order_independent(sample_db):
    anchors = anchors_from_db(sample_db)
    h1, h2 = _digest(generate_baseline(anchors)), _digest(generate_baseline(dict(reversed(anchors.items()))))
    print("baseline sha256:", h1)
    assert h1 == h2
    assert _digest(generate_baseline(anchors, seed=7)) != h1  # the seed matters


def test_baseline_invariants(sample_db):
    for r in generate_baseline(anchors_from_db(sample_db)):
        assert r["night_flow_kl_h"] < r["inflow_kl"] / 24, r            # README invariant
        assert r["inflow_kl"] >= r["metered_consumption_kl"], r          # loss never negative
        assert r["metered_consumption_kl"] > 0 and r["night_flow_kl_h"] > 0


def test_baseline_anchored_levels(sample_db):
    """Medians sit on each DMA's own first normal day (what A-13/§6.6 calibration assumes)."""
    anchors = anchors_from_db(sample_db)
    rows = _by_dma(generate_baseline(anchors))
    for dma_id, a in anchors.items():
        nf = statistics.median(r["night_flow_kl_h"] for r in rows[dma_id])
        cons = statistics.median(r["metered_consumption_kl"] for r in rows[dma_id])
        loss = statistics.median(r["inflow_kl"] - r["metered_consumption_kl"] for r in rows[dma_id])
        assert nf == pytest.approx(a["night_flow_kl_h"], rel=0.02), dma_id
        assert cons == pytest.approx(a["metered_consumption_kl"], rel=0.03), dma_id
        assert loss == pytest.approx(a["inflow_kl"] - a["metered_consumption_kl"], rel=0.10, abs=1.0), dma_id


def test_baseline_weekly_cycle_visible(sample_db):
    rows = _by_dma(generate_baseline(anchors_from_db(sample_db)))["DMA-GUL-014"]
    by_wd = defaultdict(list)
    for r in rows:
        by_wd[_dt(r["ts"]).weekday()].append(r["metered_consumption_kl"])
    means = [statistics.mean(v) for _, v in sorted(by_wd.items())]
    spread = (max(means) - min(means)) / statistics.mean(means)
    assert 0.03 < spread < 0.09  # ±3 % sine → ~6 % peak to trough, plus noise


def test_baseline_anchor_skips_billing_day(master_db, tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                 "DMA-DHN-003,2025-11-27T00:00:00Z,520.8,12.5,391.5,billing_batch\n"
                 "DMA-DHN-003,2025-11-28T00:00:00Z,380.2,12.4,390.0,ok\n", encoding="utf-8")
    ingest_file(f, "upload", conn=master_db)
    warnings: list[str] = []
    a = anchors_from_db(master_db, warnings)
    assert a["DMA-DHN-003"]["ts"] == "2025-11-28T00:00:00Z"   # not the billing-artifact row
    assert len(warnings) == 7 and all("skipped" in w for w in warnings)  # the 7 DMAs without data


# ------------------------------------------------------------------ storing
def test_baseline_store_is_idempotent_and_keeps_originals(sample_db):
    originals = [tuple(r) for r in sample_db.execute(
        "SELECT dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, flags FROM dma_metric ORDER BY dma_id, ts")]
    r1 = store_baseline(sample_db)
    assert (r1.accepted, r1.rejected, r1.error) == (8 * DAYS, 0, None)
    r2 = store_baseline(sample_db)
    assert (r2.accepted, r2.unchanged, r2.rejected) == (0, 8 * DAYS, 0)
    after = [tuple(r) for r in sample_db.execute(
        "SELECT dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, flags FROM dma_metric "
        "WHERE source='sample' ORDER BY dma_id, ts")]
    assert after == originals                                   # originals untouched
    assert sample_db.execute("SELECT COUNT(*) FROM dma_metric WHERE source='generated' "
                             "AND generator_version=?", (GENERATOR_VERSION,)).fetchone()[0] == 8 * DAYS
    run = sample_db.execute("SELECT file, source FROM ingest_run WHERE id=?", (r1.run_id,)).fetchone()
    assert (run["file"], run["source"]) == (f"generated:{GENERATOR_VERSION}", "generated")


def test_baseline_store_without_metrics_is_a_noop(master_db):
    r = store_baseline(master_db)
    assert r.accepted == 0 and r.error is None and len([w for w in r.warnings if "skipped" in w]) == 8
