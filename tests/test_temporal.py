"""A-13: R1 temporal / NRW anomaly role (ARCHITECTURE.md §6.3 R1, §6.2; TASKS.md A-13)."""

from __future__ import annotations

from datetime import datetime

import pytest

import app.engine as engine
from app.gen.baseline import store_baseline
from app.ingest import ingest_file
from app.obs.view import build_view
from app.roles.base import flag_quality
from app.roles.temporal import assess, temporal

SAMPLES = ["landmark_gazetteer.csv", "critical_sites.csv", "crews.csv", "work_orders.csv",
           "pressure_events.csv", "dma_metrics.csv", "citizen_reports.csv", "dma_boundaries.geojson"]
SCEN = {"a": ["scenario_a_billing_spike/dma_metrics_overlay.csv"],
        "b": ["scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b_report_flood/dma_metrics_overlay.csv"],
        "c": ["scenario_c_stale_pressure/pressure_feed_status.json"],
        "d": ["scenario_d_combined_stress/dma_metrics_overlay.csv"],
        "e": ["scenario_e_case_closure/work_order_update.json", "scenario_e_case_closure/dma_metrics_normalize.csv"]}


def at(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


AS_OF = at("2025-12-01T18:00:00Z")


@pytest.fixture()
def db(master_db, data_dir):
    for f in SAMPLES:
        ingest_file(data_dir / "samples" / f, "sample", conn=master_db)
    store_baseline(master_db)
    return master_db


def replay(db, data_dir, sid):
    for rel in SCEN[sid]:
        assert ingest_file(data_dir / "scenarios" / rel, f"scenario_{sid}", conn=db).rejected == 0


def r1(db, dma, when=AS_OF):
    return temporal(build_view(db, when))[dma]


# ------------------------------------------------------------------ fresh state
def test_temporal_gul_uplift_and_loss_widening(db):
    o = r1(db, "DMA-GUL-014")
    e = o.evidence
    print(f"GUL-014: uplift {e['nf_uplift_pct']}% z {e['nf_z']} loss {e['loss_kl']} vs {e['baseline_loss_kl']} "
          f"→ s {o.score} c {o.confidence} {o.pattern} cusum {e['cusum_onset']} iforest {e['iforest_outlier']}")
    assert e["nf_uplift_pct"] == pytest.approx(18.1, abs=0.5)
    assert o.pattern[:2] == ["night_flow_uplift", "apparent_loss_widening"] and "multi_cause" not in o.pattern
    base = 0.5 * (e["nf_uplift_pct"] - 5) / 25 + 0.5 * min(1, e["loss_ratio"] - 1.2)  # §6.3 formula ≈ 0.70
    assert base == pytest.approx(0.70, abs=0.02)
    assert o.score == pytest.approx(base + (0.05 if e["iforest_outlier"] else 0), abs=0.01)  # + IsolationForest bonus
    assert o.confidence == 0.85 and o.status == "ok"
    assert e["cusum_onset"] is not None and at(e["cusum_onset"]) <= at("2025-12-01T00:00:00Z")


def test_temporal_mdp_fresh_is_loss_not_multi_cause(db):
    o = r1(db, "DMA-MDP-007")
    print(f"MDP-007 12-01: uplift {o.evidence['nf_uplift_pct']}% consumption {o.evidence['consumption_pct']}% "
          f"→ s {o.score} {o.pattern}")
    assert {"night_flow_uplift", "apparent_loss_widening"} <= set(o.pattern)
    assert "multi_cause" not in o.pattern and o.evidence["consumption_pct"] < 12
    assert o.score == pytest.approx(1.0, abs=0.01)


def test_temporal_flat_dmas_have_no_signal(db):
    out = temporal(build_view(db, AS_OF))
    for dma in ("DMA-DHN-003", "DMA-JTR-002", "DMA-UTT-011", "DMA-BRD-005", "DMA-MOT-012", "DMA-MDP-019"):
        assert out[dma].pattern == [] and out[dma].score < 0.2, (dma, out[dma])
        assert out[dma].evidence["cusum_onset"] is None, dma  # no "drift since" claim on a flat DMA


# ------------------------------------------------------------------ scenarios
def test_temporal_scenario_a_billing_artifact(db, data_dir):
    replay(db, data_dir, "a")
    o = r1(db, "DMA-JTR-002", at("2025-12-02T00:00:00Z"))
    assert o.pattern == ["billing_artifact"] and o.evidence["loss_kl"] == -150.0
    assert o.score < 0.2  # an artifact never looks like a leak to R1


def test_temporal_scenario_d_multi_cause_only_at_12_03(db, data_dir):
    replay(db, data_dir, "d")
    demand = {}
    for day in ("2025-12-01", "2025-12-02", "2025-12-03"):
        o = r1(db, "DMA-MDP-007", at(f"{day}T00:00:00Z"))
        demand[day] = (o.evidence["consumption_pct"], o.pattern)
    print("MDP-007 measured demand:", {d: v[0] for d, v in demand.items()})
    assert "multi_cause" not in demand["2025-12-01"][1] and "multi_cause" not in demand["2025-12-02"][1]
    assert "multi_cause" in demand["2025-12-03"][1]
    assert demand["2025-12-02"][0] < 12 <= demand["2025-12-03"][0]


def test_temporal_scenario_c_quality_product(db, data_dir):
    replay(db, data_dir, "c")
    gul, mdp = r1(db, "DMA-GUL-014"), r1(db, "DMA-MDP-007")
    assert gul.evidence["metric_quality"] == 0.35 and gul.confidence == pytest.approx(0.85 * 0.35, abs=0.001)
    assert mdp.evidence["metric_quality"] == 0.5 and mdp.confidence == pytest.approx(0.425, abs=0.001)
    assert gul.status == mdp.status == "degraded"
    assert gul.score == r1(db, "DMA-GUL-014").score  # stale lowers confidence, not signal (§6.4)
    assert flag_quality(["stale", "estimated", "stale"]) == 0.35 and flag_quality(["stale"] * 9) == 0.5


def test_temporal_scenario_b_flat_metrics(db, data_dir):
    replay(db, data_dir, "b")
    o = r1(db, "DMA-DHN-003")
    assert o.evidence["newest_source"] == "scenario_b" and o.pattern == [] and o.score < 0.2


def test_temporal_scenario_e_normalize_clears_gul(db, data_dir):
    replay(db, data_dir, "e")
    o = r1(db, "DMA-GUL-014", at("2025-12-02T00:00:00Z"))
    assert o.pattern == [] and o.score < 0.2


# ------------------------------------------------------------------ robustness + integration
def test_temporal_short_baseline_and_missing_data(master_db, tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                 "DMA-UTT-011,2025-11-30T00:00:00Z,398,11.2,405,ok\n"
                 "DMA-UTT-011,2025-12-01T00:00:00Z,398,13.5,430,ok\n", encoding="utf-8")
    ingest_file(f, "upload", conn=master_db)
    out = temporal(build_view(master_db, AS_OF))
    o = out["DMA-UTT-011"]
    assert o.confidence == 0.6 and o.evidence["baseline_rows"] == 1 and o.evidence["iforest_outlier"] is None
    assert "DMA-GUL-014" not in out  # no metrics at all → no output (engine marks it unavailable)


def test_temporal_registered_and_used_by_engine(db):
    engine.reset_memory()
    snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set())
    assert snap.roles["temporal"] == "ok" and snap.model_versions["temporal"] == "temporal-1.0"
    gul = next(a for a in snap.items if a.dma_id == "DMA-GUL-014")
    assert "night_flow_uplift" in gul.pattern and gul.evidence["nf_uplift_pct"] == pytest.approx(18.1, abs=0.5)
    assert snap.items[0].dma_id in ("DMA-MDP-007", "DMA-GUL-014")  # only R1 so far → the two leaking DMAs lead
    engine.reset_memory()


def test_temporal_never_reads_ground_truth():
    import inspect

    import app.roles.temporal as t
    assert "metrics_eval" not in inspect.getsource(t) and "ground_truth" not in inspect.getsource(t).split('"""', 2)[2]
