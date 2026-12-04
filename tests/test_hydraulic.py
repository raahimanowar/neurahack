"""A-15: R2 hydraulic / stress role (ARCHITECTURE.md §6.3 R2, §3.3; TASKS.md A-15)."""

from __future__ import annotations

from datetime import datetime

import pytest

import app.engine as engine
from app.ingest import ingest_file
from app.obs.view import build_view
from app.roles.hydraulic import hydraulic


def at(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


AS_OF = at("2025-12-01T18:00:00Z")


def r2(db, when=AS_OF):
    return hydraulic(build_view(db, when))


def scenario(db, data_dir, rel, src):
    assert ingest_file(data_dir / "scenarios" / rel, src, conn=db).rejected == 0


def test_hydraulic_gul_open_event_old_wo_urgent_sla(seeded_db):
    o = r2(seeded_db)["DMA-GUL-014"]
    e = o.evidence
    print(f"GUL-014: s {o.score} c {o.confidence} pressure {e['pressure_term']} ({e['pressure_event']}, "
          f"open {e['pressure_open']}) wo {e['wo_term']} ({e['wo']}, {e['wo_age_d']} d, SLA {e['wo_sla_hours_remaining']} h)")
    assert o.score == pytest.approx(0.67, abs=0.01)
    assert (e["pressure_event"], e["pressure_open"], e["pressure_term"]) == ("PE-4401", True, 0.6)
    assert (e["wo"], e["wo_sla_urgent"]) == ("WO-8831", True) and e["wo_age_d"] == pytest.approx(13.4, abs=0.05)
    assert o.pattern == ["pressure_stress"] and (o.confidence, o.status) == (0.8, "ok")


def test_hydraulic_mdp_demand_discount_and_decay(seeded_db):
    o = r2(seeded_db)["DMA-MDP-007"]
    e = o.evidence
    print(f"MDP-007: s {o.score} pressure {e['pressure_term']} (high event ended {e['pressure_hours_since_end']} h ago,"
          f" × 0.7 demand) wo {e['wo_term']} | {e.get('pressure_note')}")
    assert e["pressure_hours_since_end"] == pytest.approx(20.0) and e["demand_discount"] is True
    assert e["pressure_term"] == pytest.approx(0.9 * 0.5 ** (20 / 12) * 0.7, abs=1e-3)
    assert "demand-driven" in e["pressure_note"]
    assert o.score == pytest.approx(0.23, abs=0.01) and o.pattern == []


def test_hydraulic_meter_audit_ignored_and_no_sensor(seeded_db):
    out = r2(seeded_db)
    dhn, jtr = out["DMA-DHN-003"], out["DMA-JTR-002"]
    assert "wo" not in dhn.evidence                               # WO-9100 is a meter_audit
    assert dhn.score < 0.05                                       # only a low event that ended 32 h ago
    assert jtr.evidence["feed_status"] is None and jtr.confidence == 0.4  # no sensor → q 0.5
    assert jtr.evidence["wo"] == "WO-9155" and not jtr.evidence["wo_sla_urgent"]  # SLA 48 h is not < 48
    assert out["DMA-UTT-011"].score == 0.0


def test_hydraulic_scenario_c_feed_quality(seeded_db, data_dir):
    scenario(seeded_db, data_dir, "scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c")
    out = r2(seeded_db)
    gul, mdp, dhn = out["DMA-GUL-014"], out["DMA-MDP-007"], out["DMA-DHN-003"]
    assert (gul.evidence["feed_status"], gul.confidence, gul.status) == ("stale", pytest.approx(0.32), "degraded")
    assert (mdp.evidence["feed_status"], mdp.confidence) == ("offline", pytest.approx(0.2))
    assert dhn.confidence == 0.8 and dhn.status == "ok"
    assert gul.score == pytest.approx(0.67, abs=0.01)          # stale lowers confidence, not signal
    assert gul.data_as_of == at("2025-12-01T14:32:00Z")         # last live time → evidence_frozen_at (A-17)


def test_hydraulic_scenario_e_closed_wo_drops_out(seeded_db, data_dir):
    scenario(seeded_db, data_dir, "scenario_e_case_closure/work_order_update.json", "scenario_e")
    gul = r2(seeded_db, at("2025-12-02T00:00:00Z"))["DMA-GUL-014"]
    assert "wo" not in gul.evidence and gul.score == pytest.approx(0.6 * 0.6, abs=0.01)  # open PE-4401 only


def test_hydraulic_time_effects(seeded_db):
    early = r2(seeded_db, at("2025-12-01T12:00:00Z"))["DMA-GUL-014"]   # PE-4401 not started yet (14:00)
    assert "pressure_event" not in early.evidence and early.score < 0.67
    later = r2(seeded_db, at("2025-12-03T00:00:00Z"))["DMA-MDP-007"]   # event 50 h after its end
    assert later.evidence["pressure_hours_since_end"] == pytest.approx(50.0)
    assert later.evidence["pressure_term"] < 0.05


def test_hydraulic_registered_and_engine_uses_three_roles(seeded_db):
    engine.reset_memory()
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    assert snap.roles["hydraulic"] == "ok" and snap.model_versions["hydraulic"] == "hydraulic-1.0"
    top = [(a.dma_id, round(a.priority, 3)) for a in snap.items[:2]]
    print("top 2 with temporal + hydraulic + reports:", top)
    assert {d for d, _ in top} == {"DMA-MDP-007", "DMA-GUL-014"}
    gul = next(a for a in snap.items if a.dma_id == "DMA-GUL-014")
    assert "pressure_stress" in gul.pattern and gul.factors["hydraulic"].score == pytest.approx(0.67, abs=0.01)
    engine.reset_memory()
