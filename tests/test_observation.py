"""A-11: observation view (ARCHITECTURE.md §3.1; TASKS.md A-11)."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.gen.baseline import store_baseline
from app.ingest import ingest_file
from app.obs.view import build_view, source_rank

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")
SAMPLES = ["landmark_gazetteer.csv", "critical_sites.csv", "crews.csv", "work_orders.csv",
           "pressure_events.csv", "dma_metrics.csv", "citizen_reports.csv", "dma_boundaries.geojson"]
SCEN = {
    "a": ["scenario_a_billing_spike/dma_metrics_overlay.csv"],
    "b": ["scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b_report_flood/dma_metrics_overlay.csv"],
    "c": ["scenario_c_stale_pressure/pressure_feed_status.json"],
    "d": ["scenario_d_combined_stress/dma_metrics_overlay.csv"],
}


@pytest.fixture()
def db(master_db, data_dir):
    for f in SAMPLES:
        assert ingest_file(data_dir / "samples" / f, "sample", conn=master_db).rejected == 0
    assert store_baseline(master_db).accepted == 8 * 28
    return master_db


def replay(db, data_dir, sid):
    for rel in SCEN[sid]:
        r = ingest_file(data_dir / "scenarios" / rel, f"scenario_{sid}", conn=db)
        assert r.rejected == 0 and r.error is None, r


def at(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


# ------------------------------------------------------------------ newest observation
def test_observation_newest_per_dma_at_default_time(db):
    v = build_view(db, AS_OF)
    assert len(v.dmas) == 8
    newest = {d: o.newest.ts for d, o in v.dmas.items()}
    assert set(newest.values()) == {"2025-12-01T00:00:00Z"}  # every DMA has a 12-01 row
    gul = v.dmas["DMA-GUL-014"].newest
    assert (gul.night_flow_kl_h, gul.apparent_loss_kl, gul.source) == (21.5, 72.0, "sample")


def test_observation_dhn_newest_is_not_billing_and_baseline_skips_it(db):
    dhn = build_view(db, AS_OF).dmas["DMA-DHN-003"]
    print("DHN-003 newest:", dhn.newest.ts, dhn.effective_flags,
          "| baseline rows:", dhn.baseline["night_flow_kl_h"].n,
          "| 11-30 in baseline:", any(m.ts.startswith("2025-11-30") for m in dhn.baseline_rows))
    assert dhn.newest.ts == "2025-12-01T00:00:00Z" and dhn.effective_flags == ("ok",)
    assert not any(m.ts.startswith("2025-11-30") for m in dhn.baseline_rows)  # billing day excluded
    assert all(m.flags == ("ok",) for m in dhn.baseline_rows)
    assert dhn.baseline["night_flow_kl_h"].n == 28


def test_observation_baseline_window_and_stats(db):
    gul = build_view(db, AS_OF).dmas["DMA-GUL-014"]
    assert len(gul.baseline_rows) == 28
    assert gul.baseline_rows[-1].ts == "2025-11-30T00:00:00Z"  # strictly before the newest row
    assert all(m.ts < gul.newest.ts for m in gul.baseline_rows)
    nf = gul.baseline["night_flow_kl_h"]
    assert nf.median == pytest.approx(18.2, rel=0.02) and nf.mad > 0
    assert gul.baseline["apparent_loss_kl"].median == pytest.approx(35, rel=0.1)


def test_observation_future_rows_are_invisible(db, data_dir):
    replay(db, data_dir, "d")  # MDP-007 rows on 12-02 and 12-03
    assert build_view(db, AS_OF).dmas["DMA-MDP-007"].newest.ts == "2025-12-01T00:00:00Z"
    later = build_view(db, at("2025-12-03T00:00:00Z")).dmas["DMA-MDP-007"]
    assert (later.newest.ts, later.newest.source) == ("2025-12-03T00:00:00Z", "scenario_d")
    assert later.baseline_rows[-1].ts == "2025-12-02T00:00:00Z"  # 12-02 (ok) joins the baseline


def test_observation_scenario_a_artifact_is_newest_then_cleared(db, data_dir, tmp_path):
    replay(db, data_dir, "a")
    jtr = build_view(db, at("2025-12-02T00:00:00Z")).dmas["DMA-JTR-002"]
    assert jtr.newest.flags == ("billing_batch",) and jtr.newest.apparent_loss_kl == -150.0
    f = tmp_path / "m.csv"
    f.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                 "DMA-JTR-002,2025-12-03T00:00:00Z,446,14.0,461,ok\n", encoding="utf-8")
    ingest_file(f, "upload", conn=db)
    jtr = build_view(db, at("2025-12-03T00:00:00Z")).dmas["DMA-JTR-002"]
    assert jtr.newest.flags == ("ok",)                                   # a later normal row clears it
    assert not any(m.flags != ("ok",) for m in jtr.baseline_rows)        # billing row never in baseline


# ------------------------------------------------------------------ Scenario B and C
def test_observation_scenario_b_overlay_becomes_newest(db, data_dir):
    replay(db, data_dir, "b")
    dhn = build_view(db, AS_OF).dmas["DMA-DHN-003"]
    assert (dhn.newest.ts, dhn.newest.source) == ("2025-12-01T18:00:00Z", "scenario_b")
    assert dhn.baseline_rows[-1].ts == "2025-12-01T00:00:00Z"
    assert len(dhn.reports) == 10 and {r["report_id"][:5] for r in dhn.reports} == {"RPT-B"}


def test_observation_scenario_c_flags_apply_without_touching_metrics(db, data_dir):
    before = build_view(db, AS_OF).dmas
    replay(db, data_dir, "c")
    after = build_view(db, AS_OF).dmas
    gul, mdp, dhn = after["DMA-GUL-014"], after["DMA-MDP-007"], after["DMA-DHN-003"]
    print("C:", {d: o.effective_flags for d, o in after.items() if o.effective_flags != ("ok",)})
    assert gul.effective_flags == ("stale", "estimated") and gul.status_since == "2025-12-01T18:00:00Z"
    assert mdp.effective_flags == ("stale",)
    assert dhn.effective_flags == ("ok",) and not dhn.degraded
    assert gul.newest == before["DMA-GUL-014"].newest            # same values, same original ts
    assert gul.newest.ts == "2025-12-01T00:00:00Z"
    assert gul.degraded and mdp.degraded
    feeds = {s["dma_id"]: s["feed_status"] for o in after.values() for s in o.sensors}
    assert feeds == {"DMA-GUL-014": "stale", "DMA-MDP-007": "offline", "DMA-DHN-003": "live"}
    assert build_view(db, AS_OF).global_ingest_status == "degraded"


def test_observation_status_rules_older_or_future(db, tmp_path):
    import json
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"global_ingest_status": "ok", "sensors": [], "dma_metric_overlay": [
        {"dma_id": "DMA-UTT-011", "ts": "2025-11-30T00:00:00Z", "data_quality_flags": ["stale"]},   # before newest
        {"dma_id": "DMA-BRD-005", "ts": "2025-12-01T20:00:00Z", "data_quality_flags": ["stale"]}]})) # after as_of
    ingest_file(f, "upload", conn=db)
    v = build_view(db, AS_OF)
    assert v.dmas["DMA-UTT-011"].effective_flags == ("ok",)
    assert v.dmas["DMA-BRD-005"].effective_flags == ("ok",)
    assert build_view(db, at("2025-12-01T20:00:00Z")).dmas["DMA-BRD-005"].effective_flags == ("stale",)


def test_observation_source_precedence_on_equal_ts(db, data_dir, tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                 "DMA-GUL-014,2025-12-01T00:00:00Z,706,30.0,800,ok\n", encoding="utf-8")
    ingest_file(f, "scenario_d", conn=db)  # same ts as the sample row, different source
    gul = build_view(db, AS_OF).dmas["DMA-GUL-014"]
    assert (gul.newest.source, gul.newest.night_flow_kl_h) == ("scenario_d", 30.0)
    assert [m.ts for m in gul.series].count("2025-12-01T00:00:00Z") == 1
    assert source_rank("scenario_e") > source_rank("upload") > source_rank("sample") > source_rank("generated")


def test_observation_offset_timestamps_compare_correctly(db, tmp_path):
    f = tmp_path / "o.csv"  # 2025-12-02T05:00+06:00 == 2025-12-01T23:00Z: after as_of, must be invisible
    f.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                 "DMA-MOT-012,2025-12-02T05:00:00+06:00,240,7.0,252,ok\n"
                 "DMA-MOT-012,2025-12-01T20:00:00+06:00,239,7.0,251,ok\n", encoding="utf-8")  # 14:00Z: visible
    ingest_file(f, "upload", conn=db)
    assert build_view(db, AS_OF).dmas["DMA-MOT-012"].newest.ts == "2025-12-01T20:00:00+06:00"


# ------------------------------------------------------------------ context
def test_observation_context_filtered_to_as_of(db):
    v = build_view(db, AS_OF)
    gul, mdp = v.dmas["DMA-GUL-014"], v.dmas["DMA-MDP-007"]
    assert [r["report_id"] for r in gul.reports] == ["RPT-1001", "RPT-1002", "RPT-1003"]  # 16:05–16:14
    assert mdp.reports == []                                            # RPT-1010 is 11-30: outside 6 h
    assert [w["wo_id"] for w in gul.work_orders] == ["WO-8831"]
    assert [e["event_id"] for e in gul.pressure_events] == ["PE-4401"]
    assert {s["site_type"] for s in gul.critical_sites} == {"clinic", "school"}
    assert len(v.crews) == 5 and gul.info["geom_json"]
    early = build_view(db, at("2025-11-30T00:00:00Z"))
    assert early.dmas["DMA-GUL-014"].pressure_events == []             # PE-4401 starts 12-01 14:00
    assert [w["wo_id"] for w in early.dmas["DMA-JTR-002"].work_orders] == []  # WO-9155 opened 11-30 06:00


def test_observation_requires_aware_time(db):
    with pytest.raises(ValueError):
        build_view(db, datetime(2025, 12, 1, 18))


def test_observation_never_reads_ground_truth():
    import inspect

    import app.obs.view as view
    assert "metrics_eval" not in inspect.getsource(view).split('"""', 2)[2]  # code, not the docstring
