"""A-12: fusion config, aggregation, ranker, engine (ARCHITECTURE.md §4, §6.2, §6.4; PLAN.md §3.1)."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

import pytest

import app.engine as engine
from app.contracts import RoleOutput
from app.fusion import config as cfg
from app.fusion.policy import aggregate
from app.gen.baseline import store_baseline
from app.ingest import ingest_file

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")
SAMPLES = ["landmark_gazetteer.csv", "critical_sites.csv", "crews.csv", "work_orders.csv",
           "pressure_events.csv", "dma_metrics.csv", "citizen_reports.csv", "dma_boundaries.geojson"]


@pytest.fixture()
def db(master_db, data_dir):
    for f in SAMPLES:
        ingest_file(data_dir / "samples" / f, "sample", conn=master_db)
    store_baseline(master_db)
    engine.reset_memory()
    yield master_db
    engine.reset_memory()


def out(role, dma, s, c, status="ok", **ev):
    return RoleOutput(role=role, dma_id=dma, status=status, score=s, confidence=c, evidence=ev, version="test-1")


def fixed_roles(table: dict[str, dict[str, tuple[float, float]]]):
    """Fake roles returning fixed (score, confidence) per DMA: {role: {dma: (s, c)}}."""
    # Like real roles, cover every DMA in the view (unlisted DMAs: no signal, c 0.5).
    return {role: (lambda view, role=role, rows=rows: {d: out(role, d, *rows.get(d, (0.0, 0.5))) for d in view.dmas})
            for role, rows in table.items()}


# §6.6 fresh calibration inputs (role scores/confidences documented in ARCHITECTURE.md §6.6)
CALIBRATION = {
    "temporal": {"DMA-GUL-014": (0.69, 0.85), "DMA-MDP-007": (1.00, 0.85)},
    "hydraulic": {"DMA-GUL-014": (0.67, 0.80), "DMA-MDP-007": (0.23, 0.80)},
    "reports": {"DMA-GUL-014": (2 / 6, 0.50), "DMA-MDP-007": (0.0, 0.30)},
    "impact": {"DMA-GUL-014": (0.59, 0.90), "DMA-MDP-007": (0.86, 0.90)},
}


# ------------------------------------------------------------------ aggregation (§6.4)
def test_engine_aggregate_matches_calibration_math():
    gul = {r: out(r, "G", *CALIBRATION[r]["DMA-GUL-014"]) for r in cfg.ROLES}
    mdp = {r: out(r, "M", *CALIBRATION[r]["DMA-MDP-007"]) for r in cfg.ROLES}
    g, m = aggregate(gul), aggregate(mdp)
    print(f"GUL priority {g.priority:.3f} conf {g.confidence:.3f} | MDP priority {m.priority:.3f} conf {m.confidence:.3f}")
    assert g.priority == pytest.approx(0.514, abs=0.01) and g.confidence == pytest.approx(0.80, abs=0.01)
    assert m.priority == pytest.approx(0.537, abs=0.01) and m.confidence == pytest.approx(0.84, abs=0.01)
    assert m.priority > g.priority


def test_engine_impact_never_enters_confidence():
    base = {r: out(r, "X", 0.6, 0.8) for r in cfg.ROLES}
    other = {**base, "impact": out("impact", "X", 0.6, 0.1)}
    assert aggregate(base).confidence == aggregate(other).confidence
    assert aggregate({**base, "impact": out("impact", "X", 1.0, 0.8)}).priority > aggregate(base).priority


def test_engine_renormalizes_over_available_roles():
    full = {r: out(r, "X", 0.5, 0.8) for r in cfg.ROLES}
    no_h = {**full, "hydraulic": out("hydraulic", "X", 0, 0, status="unavailable")}
    assert aggregate(no_h).evidence == pytest.approx(0.5)          # weights renormalized, not zeroed
    assert aggregate(no_h).available == ("temporal", "reports", "impact")
    no_i = {**full, "impact": out("impact", "X", 0, 0, status="unavailable")}
    assert aggregate(no_i).impact_used == cfg.IMPACT_DEFAULT


def test_engine_no_signal_uses_mean_confidence_and_caps():
    flat = {r: out(r, "X", 0.05, 0.8) for r in cfg.ROLES}
    a = aggregate(flat)
    assert a.signal_roles == () and a.confidence == pytest.approx(0.8)
    strong = {r: out(r, "X", 1.0, 1.0) for r in cfg.ROLES}
    assert aggregate(strong).confidence == cfg.CONF_MAX
    assert cfg.confidence_label(0.75) == "high" and cfg.confidence_label(0.5) == "medium"
    assert cfg.confidence_label(0.49) == "low" and sum(cfg.WEIGHTS.values()) == pytest.approx(1)


# ------------------------------------------------------------------ engine
def test_engine_recompute_with_no_roles_still_publishes(db):
    snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles={})
    # every role unavailable → the fallback ranker takes over (A-19, ARCH §4 / §6.9)
    assert snap.snapshot_version == 1 and len(snap.items) == 8 and snap.mode == "fallback"
    assert [a.rank for a in snap.items] == list(range(1, 9))
    assert set(snap.roles.values()) == {"unavailable"}
    assert all(a.review_required and a.confidence_label == "low" for a in snap.items)
    assert snap.policy_version == "fallback-1.0" and all("FALLBACK" in a.fusion_trace for a in snap.items)
    assert engine.current() is snap
    stored = json.loads(db.execute("SELECT payload FROM queue_snapshot WHERE version=1").fetchone()[0])
    assert stored["snapshot"]["snapshot_version"] == 1
    assert set(stored["details"]) == {a.dma_id for a in snap.items}


def test_engine_dma_detail_precomputed(db):
    engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles={})
    d = engine.dma_detail("DMA-GUL-014")
    assert d.name == "Mohammadpur Beribadh" and d.series[-1].ts == datetime.fromisoformat("2025-12-01T00:00:00+00:00")
    assert d.series[-1].apparent_loss_kl == 72.0 and len(d.series) == 32   # 28 generated + 4 real days (11-28..12-01)
    assert d.series[0].apparent_loss_kl == round(d.series[0].apparent_loss_kl, 3)  # no float noise for the UI
    assert d.baseline["night_flow_kl_h_median"] == pytest.approx(18.2, rel=0.02) and d.baseline["rows"] == 28
    assert len(d.role_outputs) == 4 and engine.dma_detail("DMA-NOPE-000") is None


def test_engine_ranks_with_roles_like_calibration(db):
    snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles=fixed_roles(CALIBRATION))
    top = [(a.dma_id, a.rank, a.priority, a.confidence_label) for a in snap.items[:2]]
    print("top 2:", top)
    assert [t[0] for t in top] == ["DMA-MDP-007", "DMA-GUL-014"]
    gul = next(a for a in snap.items if a.dma_id == "DMA-GUL-014")
    assert gul.factors["temporal"].score == 0.69 and gul.factors["impact"].confidence == 0.9
    assert snap.model_versions == {r: "test-1" for r in cfg.ROLES} and set(snap.roles.values()) == {"ok"}


def test_engine_failing_role_becomes_unavailable(db):
    sink = []
    h = logging.Handler(); h.emit = sink.append
    logging.getLogger("app.engine").addHandler(h)
    try:
        def boom(view):
            raise RuntimeError("model crashed")
        roles = {**fixed_roles(CALIBRATION), "hydraulic": boom}
        snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles=roles)
    finally:
        logging.getLogger("app.engine").removeHandler(h)
    assert snap.roles["hydraulic"] == "unavailable" and snap.roles["temporal"] == "ok"
    gul = next(a for a in snap.items if a.dma_id == "DMA-GUL-014")
    assert gul.factors["hydraulic"].status == "unavailable"
    assert any("R2 hydraulic unavailable (role failed: RuntimeError)" in c for c in gul.caveats)
    assert "F6" in gul.fusion_trace
    assert any(getattr(r, "event", "") == "role.failed" for r in sink)


def test_engine_admin_toggles(db):
    one = engine.recompute("t", conn=db, as_of=AS_OF, disabled={"role:reports"}, roles=fixed_roles(CALIBRATION))
    assert one.roles["reports"] == "unavailable" and one.roles["temporal"] == "ok"
    gul = next(a for a in one.items if a.dma_id == "DMA-GUL-014")
    assert "disabled by admin toggle" in " ".join(gul.caveats)
    allx = engine.recompute("t", conn=db, as_of=AS_OF, disabled={"intel"}, roles=fixed_roles(CALIBRATION))
    assert set(allx.roles.values()) == {"unavailable"}  # A-19 adds the fallback ranker on top


def test_engine_role_status_is_role_health_not_input_quality(db):
    """A role that runs for every DMA is 'ok' even if some DMAs have degraded inputs; partial output → 'degraded'."""
    def mixed(view):
        return {d: out("hydraulic", d, 0.1, 0.4, status="degraded" if i % 2 else "ok")
                for i, d in enumerate(view.dmas)}

    def partial(view):
        return {d: out("reports", d, 0.1, 0.5) for d in list(view.dmas)[:3]}
    snap = engine.recompute("t", conn=db, as_of=AS_OF, disabled=set(), roles={"hydraulic": mixed, "reports": partial})
    assert (snap.roles["hydraulic"], snap.roles["reports"], snap.roles["temporal"]) == ("ok", "degraded", "unavailable")


def test_engine_uses_b02_clock_and_state_by_default(db):
    import app.clock as clock
    import app.state as state

    clock.advance_to(datetime.fromisoformat("2025-12-02T00:00:00+00:00"))
    state.disable("role:temporal")
    try:
        snap = engine.recompute("test")  # own connection via DB_PATH (this test's DB), clock, state, registry
    finally:
        state.restore()
    assert snap.as_of == datetime.fromisoformat("2025-12-02T00:00:00+00:00")
    assert snap.roles["temporal"] == "unavailable"


def test_engine_concurrent_recomputes_are_serialized(db):
    errors: list[Exception] = []

    def run():
        try:
            engine.recompute("thread", as_of=AS_OF, disabled=set(), roles={})
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    versions = [v for (v,) in db.execute("SELECT version FROM queue_snapshot ORDER BY version")]
    assert versions == [1, 2, 3, 4] and engine.current().snapshot_version == 4


def test_engine_logs_recompute_events(db):
    sink = []
    h = logging.Handler(); h.emit = sink.append
    logging.getLogger("app.engine").addHandler(h)
    try:
        engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles={})
    finally:
        logging.getLogger("app.engine").removeHandler(h)
    events = [getattr(r, "event", "") for r in sink]
    assert [e for e in events if e.startswith("recompute")] == ["recompute.started", "recompute.finished"]
    assert events.index("recompute.finished") == len(events) - 1 and "fusion.rule_fired" in events


def test_engine_fills_the_three_alerts_on_every_item(db):
    """A-20: the engine fills alert_en / alert_bn / alert_banglish for every ranked item."""
    snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles={})
    for a in [*snap.items, *snap.unranked]:
        assert a.alert_en.strip(), f"{a.dma_id} has no alert_en"
        assert a.alert_bn.strip(), f"{a.dma_id} has no alert_bn"
        assert a.alert_banglish and a.alert_banglish.strip(), f"{a.dma_id} has no alert_banglish"
        assert a.dma_id in a.alert_en


def test_engine_alerts_are_safe_and_traceable(db):
    """A-20: no banned wording; every number in an alert comes from the assessment.

    The alert header ("DMA-GUL-014 (Gulshan):") carries the name, which may itself contain
    digits ("Dhanmondi Rd 27 West") — those are not readings, so the header is stripped first.
    """
    import re

    banned = ("confirmed leak", "theft", "illegal", "fraud", "culprit")
    num_re = re.compile(r"(?<![A-Za-z0-9_\-.])\d+(?:\.\d+)?(?![A-Za-z0-9_\-])")
    snap = engine.recompute("test", conn=db, as_of=AS_OF, disabled=set(), roles={})
    for a in [*snap.items, *snap.unranked]:
        low = a.alert_en.lower()
        for word in banned:
            assert word not in low, f"{a.dma_id}: banned word {word!r}"
        known = {float(v) for v in a.evidence.values() if isinstance(v, (int, float))}
        known |= {float(a.confidence), float(a.priority)}
        body = a.alert_en.split(":", 1)[-1]  # drop the "DMA-ID (name):" header
        for m in num_re.finditer(body):
            token = m.group(0)
            assert float(token) in known, f"{a.dma_id}: unexplained number {token!r}"
