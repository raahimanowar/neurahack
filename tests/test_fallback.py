"""A-19: fallback ranker + role toggles (ARCHITECTURE.md §4, §6.9, §10; brief §10 "Model service unavailable")."""

from __future__ import annotations

import logging
from datetime import datetime

import pytest

import app.engine as engine
from app.fusion import config as cfg
from app.roles import load_all

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")


@pytest.fixture(autouse=True)
def _fresh():
    engine.reset_memory()
    yield
    engine.reset_memory()


@pytest.fixture()
def logs():
    sink: list[logging.LogRecord] = []
    h = logging.Handler()
    h.emit = sink.append
    lg = logging.getLogger("app.engine")
    lg.addHandler(h)
    yield sink
    lg.removeHandler(h)


def _all(snap):
    return [*snap.items, *snap.unranked]


def test_fallback_intel_toggle_switches_mode(seeded_db, logs):
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"intel"})
    assert snap.mode == "fallback" and snap.policy_version == cfg.FALLBACK_POLICY_VERSION
    assert all(r == "unavailable" for r in snap.roles.values())
    for a in _all(snap):
        assert a.review_required and a.confidence == cfg.FALLBACK_CONFIDENCE and a.confidence_label == "low"
        assert a.fusion_trace[0] == "FALLBACK" and all(f.status == "unavailable" for f in a.factors.values())
        assert "dispatch" not in a.next_step.lower()
    assert [a.rank for a in snap.items] == list(range(1, len(snap.items) + 1))
    assert any(getattr(r, "event", "") == "fallback.activated" and r.levelno == logging.WARNING for r in logs)


def test_fallback_still_ranks_real_signal_first(seeded_db):
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"intel"})
    top2 = {a.dma_id for a in snap.items[:2]}
    assert top2 == {"DMA-MDP-007", "DMA-GUL-014"}                 # night-flow uplifts survive without roles
    assert snap.items[0].next_step.startswith("Acoustic crew")


def test_fallback_keeps_f1_artifact_unranked(seeded_db, data_dir):
    from app.ingest import ingest_file
    ingest_file(data_dir / "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv", "scenario_a", conn=seeded_db)
    snap = engine.recompute("t", conn=seeded_db, as_of=datetime.fromisoformat("2025-12-02T00:00:00+00:00"),
                            disabled={"intel"})
    jtr = next(a for a in _all(snap) if a.dma_id == "DMA-JTR-002")
    assert jtr.rank is None and "F1" in jtr.fusion_trace and jtr.next_step == "Meter audit / DMA review"


def test_fallback_opens_no_auto_cases(seeded_db):
    before = seeded_db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"intel"})
    assert seeded_db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == before
    open_ = {d for (d,) in seeded_db.execute("SELECT dma_id FROM cases WHERE state NOT IN ('resolved','closed')")}
    assert {a.dma_id for a in _all(snap) if a.case_id} == open_ & {a.dma_id for a in _all(snap)}  # still linked


def test_fallback_back_to_normal_when_toggle_cleared(seeded_db):
    assert engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"intel"}).mode == "fallback"
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    assert snap.mode == "normal" and snap.policy_version == cfg.POLICY_VERSION


def test_single_role_toggle_is_f6_not_fallback(seeded_db):
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled={"role:hydraulic"})
    assert snap.mode == "normal" and snap.roles["hydraulic"] == "unavailable"
    gul = next(a for a in _all(snap) if a.dma_id == "DMA-GUL-014")
    assert "F6" in gul.fusion_trace and any("hydraulic unavailable" in c for c in gul.caveats)


def test_crashing_role_becomes_unavailable_and_logged(seeded_db, logs):
    roles = dict(load_all())

    def boom(view):
        raise RuntimeError("model file missing")

    roles["reports"] = boom
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set(), roles=roles)
    assert snap.mode == "normal" and snap.roles["reports"] == "unavailable"
    assert any(getattr(r, "event", "") == "role.failed" for r in logs)


def test_every_role_crashing_triggers_fallback(seeded_db):
    def boom(view):
        raise RuntimeError("down")

    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set(),
                            roles={k: boom for k in cfg.ROLES})
    assert snap.mode == "fallback" and all(a.review_required for a in _all(snap))
