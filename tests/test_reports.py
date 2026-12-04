"""A-14: R3 citizen-reports role (ARCHITECTURE.md §6.2 REPORT_*, §6.3 R3; TASKS.md A-14)."""

from __future__ import annotations

from datetime import datetime

import pytest

import app.engine as engine
from app.ingest import ingest_file
from app.obs.view import build_view
from app.roles.reports import cluster_view, reports

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")
SCEN_B = ["scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b_report_flood/dma_metrics_overlay.csv"]
EXPECTED_B_CLUSTER = ["RPT-B-0001", "RPT-B-0002", "RPT-B-0003", "RPT-B-0008", "RPT-B-0010"]


@pytest.fixture()
def db(master_db, data_dir):
    for f in ("landmark_gazetteer.csv", "dma_metrics.csv", "citizen_reports.csv"):
        ingest_file(data_dir / "samples" / f, "sample", conn=master_db)
    return master_db


@pytest.fixture()
def db_b(db, data_dir):
    for rel in SCEN_B:
        assert ingest_file(data_dir / "scenarios" / rel, "scenario_b", conn=db).rejected == 0
    return db


def test_reports_scenario_b_exactly_six_unique(db_b):
    v = build_view(db_b, AS_OF)
    cl = cluster_view(v)["DMA-DHN-003"]
    for g in cl.groups:
        print("  cluster:", g)
    assert cl.unique == 6
    assert cl.groups[0] == EXPECTED_B_CLUSTER
    assert sorted(g[0] for g in cl.groups[1:]) == ["RPT-B-0004", "RPT-B-0005", "RPT-B-0006", "RPT-B-0007", "RPT-B-0009"]
    o = reports(v)["DMA-DHN-003"]
    assert (o.score, o.confidence, o.pattern) == (1.0, 0.7, ["report_cluster"])
    assert o.evidence["reports_raw"] == 10 and o.evidence["report_span_min"] == 18.0
    assert o.evidence["reports_via_landmark_or_text"] == 3  # 0005/0007/0009 had no dma_id_hint


def test_reports_threshold_sensitivity(db_b):
    """Measured (A-14): 0.8 → 6, 0.7 → 6, 0.6 → 4, 0.5 → 3. F3 needs ≥ 3, so it fires across the range."""
    v = build_view(db_b, AS_OF)
    got = {th: cluster_view(v, threshold=th)["DMA-DHN-003"].unique for th in (0.8, 0.7, 0.6, 0.5)}
    print("sensitivity:", got)
    assert got == {0.8: 6, 0.7: 6, 0.6: 4, 0.5: 3}
    assert min(got.values()) >= 3


def test_reports_gul_two_unique_and_mdp_none(db):
    out = reports(build_view(db, AS_OF))
    gul, mdp = out["DMA-GUL-014"], out["DMA-MDP-007"]
    assert gul.evidence["report_clusters"] == [["RPT-1001", "RPT-1003"], ["RPT-1002"]]
    assert gul.score == pytest.approx(2 / 6, abs=1e-3) and gul.confidence == 0.5 and gul.pattern == []
    assert (mdp.score, mdp.confidence, mdp.evidence["reports_raw"]) == (0.0, 0.3, 0)  # RPT-1010 is outside 6 h
    assert set(out) == set(build_view(db, AS_OF).dmas)  # every DMA gets an output


def test_reports_window_moves_with_as_of(db_b):
    edge = reports(build_view(db_b, datetime.fromisoformat("2025-12-01T23:10:00+00:00")))  # window 17:10–23:10
    assert edge["DMA-DHN-003"].evidence["reports_raw"] == 4    # RPT-B-0007..0010 (17:10–17:18)
    assert edge["DMA-GUL-014"].evidence["reports_raw"] == 0    # 16:05–16:14 already outside
    later = reports(build_view(db_b, datetime.fromisoformat("2025-12-02T00:00:00+00:00")))  # window 18:00–00:00
    assert later["DMA-DHN-003"].evidence["reports_raw"] == 0 and later["DMA-DHN-003"].score == 0.0


def test_reports_saturation_and_needs_review_quality(db, tmp_path):
    rows = ["report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of"]
    texts = ["pipe burst near the school", "no water since morning", "very low pressure today", "leak on main road",
             "water coming out of the footpath", "taps are dry", "brown water from the tap", "pump not working"]
    for i, t in enumerate(texts):
        rows.append(f"R{i},2025-12-01T{12 + i // 2:02d}:{(i % 2) * 40:02d}:00Z,app,{t},en,Johnson Road,,,,")
    rows.append("R9,2025-12-01T17:00:00Z,app,water everywhere,en,Johnson Road,DMA-GUL-014,,,")  # hint ≠ landmark
    f = tmp_path / "r.csv"
    f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    ingest_file(f, "upload", conn=db)
    out = reports(build_view(db, AS_OF))
    brd = out["DMA-BRD-005"]
    assert brd.evidence["reports_unique"] == 8 and brd.score == 1.0      # saturates at 6
    assert brd.confidence == 0.7                                          # capped: reports alone are never "high"
    gul = out["DMA-GUL-014"]  # R9 counted for GUL (hint wins) but flagged for review
    assert gul.evidence["reports_needing_review"] == 1 and gul.status == "degraded"
    assert gul.confidence == pytest.approx(0.6 * (1 - 0.5 * 1 / 4), abs=1e-3)


def test_reports_explicit_duplicate_link_outside_window_does_not_merge(db, tmp_path):
    f = tmp_path / "d.csv"
    f.write_text("report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
                 "X1,2025-12-01T17:00:00Z,app,completely different words here,en,Motijheel,,,,RPT-OLD-1\n",
                 encoding="utf-8")
    ingest_file(f, "upload", conn=db)
    mot = reports(build_view(db, AS_OF))["DMA-MOT-012"]
    assert mot.evidence["reports_unique"] == 1


def test_reports_registered_in_engine_with_temporal(db_b):
    engine.reset_memory()
    snap = engine.recompute("test", conn=db_b, as_of=AS_OF, disabled=set())
    assert snap.roles["reports"] == "ok" and snap.model_versions["reports"] == "reports-1.0"
    dhn = next(a for a in snap.items if a.dma_id == "DMA-DHN-003")
    assert dhn.factors["reports"].score == 1.0 and "report_cluster" in dhn.pattern
    assert dhn.factors["temporal"].score < 0.2  # metrics flat under the flood (F3 applies in A-17)
    engine.reset_memory()
