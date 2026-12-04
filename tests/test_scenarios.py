"""A-21 — scenario replays A–E (ARCHITECTURE.md §3.5, §8.2; TASKS.md A-21).

Acceptance:

- every replay is **idempotent**: the second run reports ``unchanged`` and inserts nothing
  (no duplicate rows, no duplicate audit rows, no rejects);
- the clock advances to the §3.5 table (``max(as_of, scenario_as_of)``) and never backwards;
- B and C are **order-independent**: ``reset → B → C`` and ``reset → C → B`` give the same
  canonical snapshot hash;
- Scenario C keeps the original metric ``ts`` and creates **no** metric rows;
- Scenario E closes ``CASE-WO-8831`` via ``system:wo_sync`` and preserves the owner;
- re-replaying E adds **no** audit row.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.fusion.ranker import canonical_snapshot
from app.ingest.scenarios import SCENARIOS, replay

KEYS = ("a", "b", "c", "d", "e")


@pytest.fixture()
def seeded(tmp_db):
    from app.ingest.seed import seed_if_empty

    seed_if_empty(tmp_db)
    return tmp_db


def _counts(conn) -> dict[str, int]:
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("dma_metric", "dma_status", "citizen_report", "sensor_feed", "work_order",
                      "cases", "case_audit")}


# --------------------------------------------------------------------------- catalogue
def test_all_five_scenarios_are_defined():
    assert set(SCENARIOS) == set(KEYS)


def test_scenario_as_of_matches_architecture_table():
    assert SCENARIOS["a"].as_of == "2025-12-02T00:00:00Z"
    assert SCENARIOS["b"].as_of == "2025-12-01T18:00:00Z"
    assert SCENARIOS["c"].as_of == "2025-12-01T18:00:00Z"
    assert SCENARIOS["d"].as_of == "2025-12-03T00:00:00Z"
    assert SCENARIOS["e"].as_of == "2025-12-02T00:00:00Z"


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError):
        replay("z")


# --------------------------------------------------------------------------- idempotency
@pytest.mark.parametrize("key", KEYS)
def test_replay_is_idempotent(seeded, key):
    first = replay(key, seeded, recompute=False)
    assert first.ok, first.errors
    before = _counts(seeded)

    second = replay(key, seeded, recompute=False)
    assert second.ok, second.errors
    assert second.accepted == 0, f"{key}: second run accepted {second.accepted} rows"
    assert second.unchanged == first.accepted, f"{key}: second run should report unchanged"
    assert second.rejected == 0, f"{key}: second run rejected rows"
    assert _counts(seeded) == before, f"{key}: row counts changed on the second run"


@pytest.mark.parametrize("key", KEYS)
def test_replay_logs_the_scenario_event(seeded, key, caplog):
    import logging

    sink = []
    h = logging.Handler()
    h.emit = sink.append
    logging.getLogger("app.ingest.scenarios").addHandler(h)
    try:
        replay(key, seeded, recompute=False)
    finally:
        logging.getLogger("app.ingest.scenarios").removeHandler(h)
    events = [getattr(r, "event", "") for r in sink]
    assert "scenario.replayed" in events


# --------------------------------------------------------------------------- clock
def test_clock_advances_to_the_scenario_time(seeded):
    from app.clock import as_of

    assert as_of(seeded).isoformat().startswith("2025-12-01T18:00")
    r = replay("d", seeded, recompute=False)
    assert r.clock_advanced
    assert as_of(seeded).isoformat().startswith("2025-12-03T00:00")


def test_clock_never_moves_backwards(seeded):
    from app.clock import as_of

    replay("d", seeded, recompute=False)          # → 12-03
    before = as_of(seeded)
    r = replay("b", seeded, recompute=False)      # → 12-01 (earlier)
    assert not r.clock_advanced
    assert as_of(seeded) == before


# --------------------------------------------------------------------------- scenario C
def test_scenario_c_creates_no_metric_rows_and_keeps_ts(seeded):
    before_metrics = seeded.execute(
        "SELECT dma_id, ts, metered_consumption_kl FROM dma_metric ORDER BY dma_id, ts").fetchall()
    before_status = seeded.execute("SELECT COUNT(*) FROM dma_status").fetchone()[0]

    replay("c", seeded, recompute=False)

    after_metrics = seeded.execute(
        "SELECT dma_id, ts, metered_consumption_kl FROM dma_metric ORDER BY dma_id, ts").fetchall()
    assert after_metrics == before_metrics, "Scenario C must not create or change metric rows"
    assert seeded.execute("SELECT COUNT(*) FROM dma_status").fetchone()[0] > before_status


def test_scenario_c_marks_the_feeds_stale_and_offline(seeded):
    replay("c", seeded, recompute=False)
    feeds = dict(seeded.execute("SELECT sensor_id, feed_status FROM sensor_feed"))
    assert feeds.get("SNS-GUL-14A") == "stale"
    assert feeds.get("SNS-MDP-07B") == "offline"


# --------------------------------------------------------------------------- scenario E
def test_scenario_e_closes_the_case_via_wo_sync(seeded):
    from app.cases.service import case_summary

    replay("e", seeded, recompute=False)
    row = seeded.execute("SELECT state, owner FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()
    assert row is not None
    state, owner = row
    assert state == "closed", f"CASE-WO-8831 is {state}, expected closed"

    audit = seeded.execute(
        "SELECT actor, actor_role, to_state FROM case_audit WHERE case_id = 'CASE-WO-8831' "
        "ORDER BY id DESC LIMIT 1").fetchone()
    assert audit is not None
    actor, actor_role, to_state = audit
    assert actor == "system:wo_sync"
    assert actor_role == "system"
    assert to_state == "closed"


def test_scenario_e_preserves_the_case_owner(seeded):
    before = seeded.execute("SELECT owner FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    replay("e", seeded, recompute=False)
    after = seeded.execute("SELECT owner FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    assert after == before, "the WO sync must not change the case owner"


def test_scenario_e_rereplay_adds_no_audit_row(seeded):
    replay("e", seeded, recompute=False)
    n = seeded.execute("SELECT COUNT(*) FROM case_audit WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    replay("e", seeded, recompute=False)
    n2 = seeded.execute("SELECT COUNT(*) FROM case_audit WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    assert n2 == n, "re-replaying E must not add an audit row"


def test_scenario_e_lowers_the_gul_priority(seeded):
    """E removes GUL-014's night-flow uplift → its priority falls by ≈ 85 % (ARCH §6.6)."""
    import app.engine as engine

    before = {a.dma_id: a for a in engine.recompute("before", conn=seeded).items}
    before_prio = before["DMA-GUL-014"].priority

    replay("e", seeded, recompute=True)
    after = {a.dma_id: a for a in engine.current().items}
    after_prio = after["DMA-GUL-014"].priority

    assert after_prio < before_prio * 0.25, f"GUL priority {before_prio} → {after_prio}"


# --------------------------------------------------------------------------- order independence
def test_b_then_c_equals_c_then_b(seeded):
    """ARCH §3.5: B and C touch different entities → the same snapshot either way."""
    import app.engine as engine
    from app.ingest.seed import reset

    reset(seeded)
    replay("b", seeded, recompute=True)
    replay("c", seeded, recompute=True)
    hash_bc = canonical_snapshot(engine.current())

    reset(seeded)
    replay("c", seeded, recompute=True)
    replay("b", seeded, recompute=True)
    hash_cb = canonical_snapshot(engine.current())

    assert hash_bc == hash_cb


# --------------------------------------------------------------------------- scenario A / D
def test_scenario_a_makes_the_billing_row_the_newest(seeded):
    import app.engine as engine

    replay("a", seeded, recompute=True)
    item = {a.dma_id: a for a in engine.current().items}
    jtr = {a.dma_id: a for a in engine.current().unranked}
    assert "DMA-JTR-002" in jtr, "the billing artifact must not stay in the ranked queue"
    assert "billing_artifact" in jtr["DMA-JTR-002"].pattern
    assert jtr["DMA-JTR-002"].rank is None


def test_scenario_d_gives_mdp_multi_cause(seeded):
    import app.engine as engine

    replay("d", seeded, recompute=True)
    mdp = {a.dma_id: a for a in engine.current().items}["DMA-MDP-007"]
    assert "multi_cause" in mdp.pattern


def test_scenario_d_alone_with_the_12_02_row_is_not_multi_cause(seeded):
    """ARCH §16.2: the 12-02 row alone is a leak onset, not a multi-cause.

    Scenario D carries two rows: 12-02 (``physical_leak_onset``) and 12-03
    (``heat_demand_surge``). Only the second one turns MDP-007 into ``multi_cause``,
    so the pattern must be absent while 12-02 is the newest observation.
    """
    import csv
    import tempfile
    from pathlib import Path

    import app.engine as engine
    from app.clock import advance_to
    from app.ingest import ingest_file
    from app.ingest.loaders import data_pack_dir

    overlay = data_pack_dir() / "scenarios" / "scenario_d_combined_stress" / "dma_metrics_overlay.csv"
    rows = list(csv.DictReader(overlay.open(encoding="utf-8")))
    only_1202 = [r for r in rows if r["ts"].startswith("2025-12-02")]
    assert len(only_1202) == 1, "expected exactly one 12-02 row in the overlay"

    path = Path(tempfile.mkdtemp()) / "only_1202.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerow(only_1202[0])
    r = ingest_file(path, "upload", conn=seeded)
    assert r.accepted == 1 and r.rejected == 0, r

    advance_to(datetime(2025, 12, 2, 0, 0, tzinfo=timezone.utc), seeded)
    engine.recompute("scenario_d_1202_only", conn=seeded)

    mdp = {a.dma_id: a for a in engine.current().items}["DMA-MDP-007"]
    assert "multi_cause" not in mdp.pattern, "12-02 alone must not be multi-cause"
    assert "F7" not in mdp.fusion_trace


# --------------------------------------------------------------------------- scenario C detail
def test_scenario_c_caps_the_confidence_and_freezes_the_evidence(seeded):
    """ARCH §16.2: GUL-014 ≤ 0.5, MDP-007 ≤ 0.35, evidence frozen at last_live_at."""
    import app.engine as engine

    replay("c", seeded, recompute=True)
    items = {a.dma_id: a for a in [*engine.current().items, *engine.current().unranked]}

    gul = items["DMA-GUL-014"]
    assert gul.confidence <= 0.5, f"GUL-014 confidence {gul.confidence} is not capped at 0.5"
    assert gul.evidence_frozen_at is not None, "the evidence must be frozen under a stale feed"

    mdp = items["DMA-MDP-007"]
    assert mdp.confidence <= 0.35, f"MDP-007 confidence {mdp.confidence} is not capped at 0.35"
    assert mdp.evidence_frozen_at is not None


def test_scenario_c_degrades_the_temporal_factor(seeded):
    """ARCH §16.2: the temporal factor is ``degraded`` when the feed goes stale."""
    import app.engine as engine

    replay("c", seeded, recompute=True)
    items = {a.dma_id: a for a in [*engine.current().items, *engine.current().unranked]}
    for dma_id in ("DMA-GUL-014", "DMA-MDP-007"):
        factor = items[dma_id].factors["temporal"]
        assert factor.status == "degraded", f"{dma_id} temporal factor is {factor.status}"
        assert "F5" in items[dma_id].fusion_trace


def test_scenario_c_does_not_change_the_metric_timestamps(seeded):
    """ARCH §16.2: scenario C keeps the original metric ``ts``."""
    before = seeded.execute(
        "SELECT dma_id, ts FROM dma_metric ORDER BY dma_id, ts").fetchall()
    replay("c", seeded, recompute=True)
    after = seeded.execute(
        "SELECT dma_id, ts FROM dma_metric ORDER BY dma_id, ts").fetchall()
    assert after == before


# --------------------------------------------------------------------------- dedup
def test_scenario_b_dedups_to_six_unique_reports(seeded):
    """ARCH §16.2 / §6.6: the report flood dedups to 6 unique messages at 0.8."""
    from app.obs.view import build_view
    from app.roles.reports import cluster_view

    replay("b", seeded, recompute=True)
    from app.clock import as_of

    view = build_view(seeded, as_of(seeded))
    clusters = cluster_view(view, threshold=0.8)
    assert clusters["DMA-DHN-003"].unique == 6


def test_the_dedup_threshold_is_sensitive(seeded):
    """The dedup threshold is a real knob: tighter similarity → more unique clusters."""
    from app.clock import as_of
    from app.obs.view import build_view
    from app.roles.reports import cluster_view

    replay("b", seeded, recompute=True)
    view = build_view(seeded, as_of(seeded))
    counts = {t: cluster_view(view, threshold=t)["DMA-DHN-003"].unique
              for t in (0.5, 0.6, 0.7, 0.8, 0.9)}
    assert counts[0.5] == 3, counts
    assert counts[0.6] == 4, counts
    assert counts[0.7] == counts[0.8] == counts[0.9] == 6, counts
    assert counts[0.5] <= counts[0.6] <= counts[0.8], "unique count must not decrease with threshold"


# --------------------------------------------------------------------------- scenario E detail
def test_scenario_e_records_the_resolution_in_the_audit(seeded):
    """ARCH §16.2: the closure is recorded with its resolution code."""
    replay("e", seeded, recompute=False)
    row = seeded.execute(
        "SELECT resolution_code, note FROM case_audit WHERE case_id = 'CASE-WO-8831' "
        "ORDER BY id DESC LIMIT 1").fetchone()
    assert row is not None
    resolution, note = row
    assert resolution == "leak_repaired", f"unexpected resolution {resolution}"
    assert note and "leak" in note.lower()


def test_scenario_e_drops_the_gul_priority_by_about_85_percent(seeded):
    """ARCH §16.2 / §16.1: GUL-014's priority falls by ≈ 85 % after the repair."""
    import app.engine as engine

    before = {a.dma_id: a for a in engine.recompute("before", conn=seeded).items}
    before_prio = before["DMA-GUL-014"].priority

    replay("e", seeded, recompute=True)
    after = {a.dma_id: a for a in engine.current().items}
    after_prio = after["DMA-GUL-014"].priority

    drop = 1 - after_prio / before_prio
    assert 0.80 <= drop <= 0.90, f"expected an ≈85 % drop, measured {drop:.1%}"
