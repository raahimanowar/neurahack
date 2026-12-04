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
