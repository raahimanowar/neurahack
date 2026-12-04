"""A-17: fusion rules F1–F9 + F10 tie-break (ARCHITECTURE.md §6.4–6.6; TASKS.md A-17)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

import app.engine as engine
from app.contracts import FusedAssessment, RoleOutput
from app.fusion import config as cfg
from app.fusion.policy import decide
from app.fusion.ranker import rank
from app.obs.view import DmaObservation, MetricObs, Stat

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")


# ------------------------------------------------------------------ helpers
def out(role, s, c, pattern=(), status="ok", **ev):
    return RoleOutput(role=role, dma_id="X", status=status, score=s, confidence=c, pattern=list(pattern),
                      evidence=ev, version="t")


def dma(sensors=(), flags=("ok",), status_since=None):
    m = MetricObs("2025-12-01T00:00:00Z", "sample", 700, 21.5, 778, flags)
    st = Stat(28, 1.0, 0.1)
    return DmaObservation(dma_id="X", info={"name": "x", "zone_code": "X"}, newest=m, effective_flags=tuple(flags),
                          status_since=status_since, baseline_rows=[], series=[m],
                          baseline={k: st for k in ("night_flow_kl_h", "apparent_loss_kl",
                                                    "metered_consumption_kl", "inflow_kl")},
                          sensors=list(sensors))


def roles(t=(0.0, 0.85), h=(0.0, 0.8), r=(0.0, 0.3), i=(0.5, 0.9), t_pat=(), t_status="ok", t_q=1.0, **extra):
    o = {"temporal": out("temporal", *t, t_pat, status=t_status, metric_quality=t_q),
         "hydraulic": out("hydraulic", *h), "reports": out("reports", *r), "impact": out("impact", *i)}
    o.update(extra)
    return o


LIVE = {"sensor_id": "S", "feed_status": "live", "last_live_at": None}
STALE = {"sensor_id": "S", "feed_status": "stale", "last_live_at": "2025-12-01T14:32:00Z"}
OFFLINE = {"sensor_id": "S", "feed_status": "offline", "last_live_at": "2025-12-01T10:05:00Z"}


# ------------------------------------------------------------------ individual rules
def test_fusion_f1_billing_artifact_unranked():
    d = decide(roles(t=(0.05, 0.85), t_pat=["billing_artifact"]), dma())
    assert d.unranked and d.review_required and "F1" in d.fusion_trace
    assert d.next_step == "Meter audit / DMA review" and any("Billing batch" in x for x in d.disagreements)
    plain = decide(roles(t=(0.05, 0.85)), dma())
    assert d.priority == pytest.approx(plain.priority * cfg.PRIORITY_MULT_ARTIFACT)


def test_fusion_f1_not_applied_when_uplift_present():
    d = decide(roles(t=(0.8, 0.85), t_pat=["billing_artifact", "night_flow_uplift"]), dma())
    assert not d.unranked and "F1" not in d.fusion_trace


def test_fusion_f2_surge_only():
    d = decide(roles(t=(0.1, 0.85), t_pat=["demand_surge"]), dma())
    assert "F2" in d.fusion_trace and d.next_step.startswith("DMA review: demand surge")


def test_fusion_f3_report_only_caps_and_verifies():
    d = decide(roles(r=(1.0, 0.7)), dma())
    assert d.fusion_trace[:1] == ["F3"] and "report_driven" in d.pattern
    assert d.confidence <= cfg.CONF_CAP_REPORT_ONLY and d.review_required
    assert d.next_step.startswith("Verify on site") and "auto" not in d.next_step.lower()


def test_fusion_f4_needs_agreement_and_clean_inputs():
    agree = decide(roles(t=(0.7, 0.85), h=(0.6, 0.8), r=(0.4, 0.5)), dma([LIVE]))
    assert "F4" in agree.fusion_trace
    lone = decide(roles(t=(0.7, 0.85)), dma([LIVE]))
    assert "F4" not in lone.fusion_trace
    stale = decide(roles(t=(0.7, 0.3), h=(0.6, 0.32), t_status="degraded", t_q=0.35,
                         hydraulic=out("hydraulic", 0.6, 0.32, status="degraded")), dma([STALE], ("stale", "estimated")))
    assert "F4" not in stale.fusion_trace          # a degraded role can't vote for agreement


def test_fusion_f5_stale_and_offline_caps_with_frozen_time():
    s = decide(roles(t=(0.7, 0.3), t_q=0.35), dma([STALE], ("stale", "estimated"), "2025-12-01T18:00:00Z"))
    assert "F5" in s.fusion_trace and s.confidence <= cfg.CONF_CAP_STALE and s.review_required
    assert s.evidence_frozen_at == datetime.fromisoformat("2025-12-01T14:32:00+00:00")
    assert any("stale since 2025-12-01T14:32:00Z" in c and "14:32Z" in c for c in s.caveats)
    assert any("Night-flow uplift while the pressure feed is stale" in x for x in s.disagreements) is False  # no uplift pattern
    o = decide(roles(t=(0.9, 0.42), t_q=0.5, t_pat=["night_flow_uplift"]), dma([OFFLINE], ("stale",)))
    assert o.confidence <= cfg.CONF_CAP_OFFLINE and "Night-flow uplift while the pressure feed is offline" in o.disagreements
    assert o.evidence_frozen_at == datetime.fromisoformat("2025-12-01T10:05:00+00:00")


def test_fusion_f5_caps_come_after_f4_boost():
    d = decide(roles(t=(0.7, 0.85), h=(0.6, 0.8)), dma([OFFLINE]))
    assert d.fusion_trace.index("F4") < d.fusion_trace.index("F5") and d.confidence == cfg.CONF_CAP_OFFLINE


def test_fusion_f6_role_down_caveat_and_multiplier():
    full = decide(roles(t=(0.7, 0.85)), dma([LIVE]))
    down = decide(roles(t=(0.7, 0.85), hydraulic=out("hydraulic", 0, 0, status="unavailable", reason="role failed: X")),
                  dma([LIVE]))
    assert "F6" in down.fusion_trace and down.confidence == pytest.approx(full.confidence * cfg.CONF_ROLE_DOWN_MULT)
    assert any(c.startswith("R2 hydraulic unavailable (role failed: X)") for c in down.caveats)


def test_fusion_f7_multi_cause_narrative():
    d = decide(roles(t=(1.0, 0.85), t_pat=["night_flow_uplift", "multi_cause"]), dma())
    assert "F7" in d.fusion_trace and any("Demand surge and suspected physical loss" in x for x in d.disagreements)
    assert d.next_step == "Acoustic crew: verify before excavation"


def test_fusion_f8_review_and_never_dispatch():
    d = decide(roles(t=(0.3, 0.4), t_pat=["night_flow_uplift"]), dma())
    assert "F8" in d.fusion_trace and d.review_required
    for step in (d.next_step,):
        assert "dispatch" not in step.lower()
    assert "auto_dispatch" not in FusedAssessment.model_fields                                         # F9


def test_fusion_always_capped_at_conf_max():
    d = decide(roles(t=(1.0, 1.0), h=(1.0, 1.0), r=(1.0, 1.0)), dma([LIVE]))
    assert d.confidence == cfg.CONF_MAX


def test_fusion_trace_order_follows_section_6_5():
    order = ["F1", "F2", "F7", "F4", "F6", "F3", "F5", "F8"]
    d = decide(roles(r=(1.0, 0.7), hydraulic=out("hydraulic", 0, 0, status="unavailable")), dma([STALE]))
    assert d.fusion_trace == sorted(d.fusion_trace, key=order.index)


# ------------------------------------------------------------------ F10 ranker
def fa(dma_id, p, loss):
    return FusedAssessment(dma_id=dma_id, priority=p, confidence=0.8, confidence_label="high", review_required=False,
                           factors={}, evidence={"excess_loss_kl": loss}, next_step="x", policy_version="p",
                           alert_en="x", alert_bn="x")


def test_fusion_f10_near_tie_goes_to_bigger_loss():
    out_ = rank([fa("DMA-GUL-014", 0.5373, 37.2), fa("DMA-MDP-007", 0.5372, 150.0), fa("DMA-DHN-003", 0.1, 0.0)])
    assert [a.dma_id for a in out_] == ["DMA-MDP-007", "DMA-GUL-014", "DMA-DHN-003"]
    assert "F10" in out_[0].fusion_trace and "F10" in out_[1].fusion_trace and "F10" not in out_[2].fusion_trace


def test_fusion_f10_not_applied_beyond_epsilon():
    out_ = rank([fa("DMA-GUL-014", 0.60, 37.2), fa("DMA-MDP-007", 0.55, 150.0)])
    assert [a.dma_id for a in out_] == ["DMA-GUL-014", "DMA-MDP-007"] and all("F10" not in a.fusion_trace for a in out_)


# ------------------------------------------------------------------ calibration (§6.6, measured)
@pytest.fixture(scope="module")
def calib():
    from eval.calibration import measure
    return {r.case: r for r in measure()}


def test_fusion_calibration_section_6_6(calib):
    from eval.calibration import table
    print("\n" + table(list(calib.values())))
    m, g = calib["Fresh MDP-007"], calib["Fresh GUL-014"]
    assert (m.rank, g.rank) == (1, 2)                                                   # F10 owner decision
    assert m.priority == pytest.approx(0.54, abs=0.03) and g.priority == pytest.approx(0.51, abs=0.03)
    assert m.confidence == pytest.approx(0.84, abs=0.03) and g.confidence == pytest.approx(0.90, abs=0.001)
    b = calib["B DHN-003"]
    assert b.priority == pytest.approx(0.11, abs=0.03) and b.confidence <= 0.5 and b.review and b.rank >= 3
    assert "report_driven" in b.pattern and "F3" in b.trace
    cg, cm = calib["C GUL-014"], calib["C MDP-007"]
    assert cg.confidence == pytest.approx(0.33, abs=0.03) and cg.label == "low" and cg.review
    assert cm.confidence == cfg.CONF_CAP_OFFLINE and "F5" in cm.trace and cm.rank in (1, 2)
    assert cg.priority == pytest.approx(g.priority, abs=1e-3)                          # stale keeps its place
    a = calib["A JTR-002"]
    assert a.rank is None and "F1" in a.trace and "billing_artifact" in a.pattern
    assert "multi_cause" in calib["D MDP-007"].pattern and "F7" in calib["D MDP-007"].trace
    e = calib["E GUL-014"]
    assert e.priority == pytest.approx(0.08, abs=0.03) and e.priority < 0.2 * g.priority  # rank refresh: big drop


# ------------------------------------------------------------------ engine bookkeeping
def test_fusion_events_and_logs_recorded(seeded_db):
    import logging
    sink = []
    h = logging.Handler(); h.emit = sink.append
    logging.getLogger("app.engine").addHandler(h)
    try:
        snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    finally:
        logging.getLogger("app.engine").removeHandler(h)
    rows = seeded_db.execute("SELECT dma_id, rules_fired FROM fusion_event WHERE snapshot_version=?",
                             (snap.snapshot_version,)).fetchall()
    assert len(rows) == 8
    fired = {d: json.loads(r) for d, r in rows}
    assert "F4" in fired["DMA-GUL-014"] and "F10" in fired["DMA-MDP-007"]
    assert sum(1 for r in sink if getattr(r, "event", "") == "fusion.rule_fired") == sum(len(v) for v in fired.values())
    assert snap.policy_version == cfg.POLICY_VERSION == "policy-1.1"
    engine.reset_memory()
