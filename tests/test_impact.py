"""A-16: R4 impact role (ARCHITECTURE.md §6.3 R4, §6.4; TASKS.md A-16)."""

from __future__ import annotations

from datetime import datetime

import pytest

import app.engine as engine
from app.fusion.policy import aggregate
from app.ingest import ingest_file
from app.obs.view import build_view
from app.roles.base import haversine_m
from app.roles.impact import impact

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")


def r4(db, when=AS_OF):
    return impact(build_view(db, when))


def test_impact_gul_and_mdp_match_calibration(seeded_db):
    out = r4(seeded_db)
    for d in ("DMA-GUL-014", "DMA-MDP-007"):
        e = out[d].evidence
        print(f"{d}: s {out[d].score} = loss {e['impact_loss_term']} + critical {e['impact_critical_term']} "
              f"+ pop {e['impact_population_term']} | excess {e['excess_loss_kl']} kL/d | sites {e['critical_sites_detail']}")
    gul, mdp = out["DMA-GUL-014"], out["DMA-MDP-007"]
    assert gul.score == pytest.approx(0.59, abs=0.01) and mdp.score == pytest.approx(0.86, abs=0.01)
    assert gul.evidence["critical_site_types"] == ["clinic", "school"]          # clinic 0.8 + 0.1 extra
    assert gul.evidence["impact_critical_term"] == pytest.approx(0.3 * 0.9)
    assert mdp.evidence["impact_loss_term"] == 0.5                              # 150 kL/d excess → capped
    assert gul.confidence == 0.9 and gul.status == "ok"


def test_impact_contributions_sum_to_score(seeded_db):
    for d, o in r4(seeded_db).items():
        e = o.evidence
        total = e["impact_loss_term"] + e["impact_critical_term"] + e["impact_population_term"]
        assert o.score == pytest.approx(total, abs=1e-3), d


def test_impact_critical_sites_and_distance(seeded_db):
    out = r4(seeded_db)
    gul = out["DMA-GUL-014"].evidence["critical_sites_detail"]
    assert all(s["distance_m"] < 400 for s in gul)                              # "clinic within 400 m"
    assert out["DMA-JTR-002"].evidence["critical_site_types"] == ["hospital"]
    assert out["DMA-UTT-011"].evidence["critical_sites"] == []
    assert haversine_m(23.7563, 90.3689, 23.7551, 90.3695) == pytest.approx(146, abs=5)


def test_impact_site_in_another_dma_within_400m_counts(seeded_db, tmp_path):
    f = tmp_path / "s.csv"   # a clinic registered under BRD-005 but ~110 m from MOT-012's centroid
    f.write_text("site_id,name,site_type,dma_id,lat,lon\nSITE-099,Edge Clinic,clinic,DMA-BRD-005,23.7318,90.4175\n",
                 encoding="utf-8")
    ingest_file(f, "upload", conn=seeded_db)
    mot = r4(seeded_db)["DMA-MOT-012"].evidence
    assert "SITE-099" in mot["critical_sites"] and mot["nearest_critical_m"] < 400


def test_impact_artifact_counts_no_loss(seeded_db, data_dir):
    ingest_file(data_dir / "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv", "scenario_a", conn=seeded_db)
    jtr = r4(seeded_db, datetime.fromisoformat("2025-12-02T00:00:00+00:00"))["DMA-JTR-002"]
    assert jtr.evidence["excess_loss_kl"] < 0 and jtr.evidence["impact_loss_term"] == 0.0


def test_impact_quality_follows_temporal(seeded_db, data_dir):
    ingest_file(data_dir / "scenarios/scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c", conn=seeded_db)
    out = r4(seeded_db)
    assert out["DMA-GUL-014"].confidence == pytest.approx(0.9 * 0.35)           # stale + estimated
    assert out["DMA-MDP-007"].confidence == pytest.approx(0.45)
    assert out["DMA-GUL-014"].score == pytest.approx(0.59, abs=0.01)           # impact itself unchanged


def test_impact_never_enters_confidence_but_scales_priority(seeded_db):
    engine.reset_memory()
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    assert set(snap.roles.values()) == {"ok"} and snap.model_versions["impact"] == "impact-1.0"
    top = [(a.dma_id, a.priority, a.confidence) for a in snap.items[:3]]
    print("4-role top 3:", top)
    assert {d for d, _, _ in top[:2]} == {"DMA-MDP-007", "DMA-GUL-014"}
    gul = next(a for a in snap.items if a.dma_id == "DMA-GUL-014")
    assert gul.factors["impact"].score == pytest.approx(0.59, abs=0.01)
    from app.obs.view import build_view
    from app.roles import load_all
    roles = load_all()
    v = build_view(seeded_db, AS_OF)
    outs = {r: roles[r](v)["DMA-GUL-014"] for r in roles}
    low = {**outs, "impact": outs["impact"].model_copy(update={"confidence": 0.1, "score": 1.0})}
    assert aggregate(low).confidence == pytest.approx(aggregate(outs).confidence)  # impact not in confidence
    assert aggregate(low).priority > aggregate(outs).priority                         # but it scales priority
    without = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"role:impact"})
    gul2 = next(a for a in without.items if a.dma_id == "DMA-GUL-014")
    assert "F6" in gul2.fusion_trace and gul2.priority != gul.priority        # role down → F6 caveat
    engine.reset_memory()
