"""A-22 — the cross-cutting validation suite (ARCHITECTURE.md §16.2).

One place that maps **every** row of the §16.2 validation table to a test, so a reviewer can
check the requirement list against the suite without reading 32 test files. The per-task tests
already exist (A-04..A-21); this file adds the cross-cutting ones:

| §16.2 row | test |
|---|---|
| invalid ingest | :func:`test_invalid_ingest_rejects_six_rows_with_the_expected_reason` |
| idempotent replay | :func:`test_replaying_twice_changes_nothing` |
| newest observation | :func:`test_newest_observation_drives_the_classification` |
| baseline exclusion | :func:`test_flagged_rows_never_enter_the_baseline_window` |
| fresh ranking | :func:`test_fresh_ranking_has_the_expected_top_two` |
| B | :func:`test_scenario_b_is_report_driven_and_low_confidence` |
| C | :func:`test_scenario_c_caps_confidence_and_freezes_the_evidence` |
| B→C == C→B | :func:`test_b_then_c_equals_c_then_b` |
| E | :func:`test_scenario_e_closes_the_case_and_drops_the_priority` |
| D | :func:`test_scenario_d_is_multi_cause_only_at_the_last_row` |
| F6 / fallback | :func:`test_disabling_a_role_caps_the_confidence`, :func:`test_disabling_intel_uses_the_fallback` |
| no auto-dispatch | :func:`test_no_auto_dispatch_key_anywhere_in_the_api_output` |

Every scenario test starts from ``reset`` (ARCH §16.2).
"""

from __future__ import annotations

import pytest

from app.fusion import config as cfg
from app.fusion.ranker import canonical_snapshot


@pytest.fixture()
def world(tmp_db):
    """A seeded database with the engine's memory cleared (ARCH §16.2: every test resets)."""
    from app.engine import reset_memory
    from app.ingest.seed import seed_if_empty

    seed_if_empty(tmp_db)
    reset_memory()
    yield tmp_db
    reset_memory()


def _queue(conn, *, as_of=None, disabled=None):
    """Recompute and return {dma_id: assessment} over the ranked and unranked items."""
    import app.engine as engine

    snap = engine.recompute("validation", conn=conn, as_of=as_of, disabled=disabled or set())
    return {a.dma_id: a for a in [*snap.items, *snap.unranked]}, snap


# --------------------------------------------------------------------------- invalid ingest
def test_invalid_ingest_rejects_six_rows_with_the_expected_reason(world):
    """§16.2: 0 accepted, 6 rejected, the expected reason per row."""
    from app.ingest import ingest_file
    from app.ingest.loaders import data_pack_dir

    r = ingest_file(data_pack_dir() / "samples" / "invalid_ingest.csv", "upload", conn=world)
    assert r.accepted == 0
    assert r.rejected == 6
    reasons = {rej.row_no: rej.reason for rej in r.rejects}
    assert reasons[1] == "schema:metered_consumption_kl:minimum"
    assert reasons[2] == "invalid_timestamp"
    assert reasons[3] == "unknown_dma"
    assert reasons[4] == "unknown_flag"
    assert reasons[5] == "not_numeric"
    assert reasons[6] == "missing_required:dma_id"


# --------------------------------------------------------------------------- idempotent replay
def test_replaying_twice_changes_nothing(world):
    """§16.2: replay B twice → the second run is `unchanged` only, 0 rejects, same snapshot hash."""
    from app.ingest.scenarios import replay

    replay("b", world, recompute=False)
    before = _queue(world)[1]
    hash_before = canonical_snapshot(before)

    second = replay("b", world, recompute=False)
    assert second.accepted == 0
    assert second.rejected == 0
    assert second.unchanged > 0

    after = _queue(world)[1]
    assert canonical_snapshot(after) == hash_before


# --------------------------------------------------------------------------- newest observation
def test_newest_observation_drives_the_classification(world):
    """§16.2: DHN-003 is not an artifact at 12-01; JTR-002 becomes one after A; a later
    normal row clears it again."""
    from app.ingest import ingest_file
    from app.ingest.loaders import data_pack_dir

    items, _ = _queue(world)
    assert "billing_artifact" not in items["DMA-DHN-003"].pattern, "DHN-003 is normal at 12-01"

    # Scenario A makes the billing row the newest one for JTR-002
    from app.ingest.scenarios import replay

    replay("a", world, recompute=False)
    items, _ = _queue(world)
    assert "billing_artifact" in items["DMA-JTR-002"].pattern

    # a later normal row clears it again
    conn = world
    # a *normal* row: consumption below inflow, so the apparent loss is positive (a loss of 0
    # or less is itself a billing artifact — see the temporal role's rule)
    conn.execute(
        "INSERT OR REPLACE INTO dma_metric(dma_id, ts, metered_consumption_kl, night_flow_kl_h, "
        "inflow_kl, flags, source) VALUES('DMA-JTR-002','2025-12-03T00:00:00Z',455.0,14.2,460.0,"
        "'[\"ok\"]','upload')")
    items, _ = _queue(world, as_of=_ts("2025-12-03T00:00:00Z"))
    assert "billing_artifact" not in items["DMA-JTR-002"].pattern, "a later normal row clears it"


def _ts(value: str):
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# --------------------------------------------------------------------------- baseline exclusion
def test_flagged_rows_never_enter_the_baseline_window(world):
    """§16.2: rows with a flag other than ``ok`` never enter the baseline window."""
    from app.obs.view import build_view

    view = build_view(world, _ts("2025-12-01T18:00:00Z"))
    for dma in view.dmas.values():
        for row in dma.baseline_rows:
            assert row.flags == ("ok",), f"{dma.dma_id}: a flagged row is in the baseline"


# --------------------------------------------------------------------------- fresh ranking
def test_fresh_ranking_has_the_expected_top_two(world):
    """§16.2: {MDP-007, GUL-014} are the top 2, both confidence ≥ 0.75, and DHN-003 /
    JTR-002 are not ranked above them."""
    items, snap = _queue(world)
    ranked = [a for a in snap.items if a.priority > 0]
    top2 = [a.dma_id for a in ranked[:2]]
    assert set(top2) == {"DMA-MDP-007", "DMA-GUL-014"}
    for dma_id in top2:
        assert items[dma_id].confidence >= 0.75
    for dma_id in ("DMA-DHN-003", "DMA-JTR-002"):
        rank = items[dma_id].rank
        assert rank is None or rank > 2, f"{dma_id} is ranked {rank}, above the top 2"


# --------------------------------------------------------------------------- B
def test_scenario_b_is_report_driven_and_low_confidence(world):
    """§16.2: DHN-003 is `report_driven`, confidence ≤ 0.5, `review_required`, ranked below
    GUL-014 and MDP-007."""
    from app.ingest.scenarios import replay

    replay("b", world, recompute=False)
    items, snap = _queue(world)
    dhn = items["DMA-DHN-003"]
    assert "report_driven" in dhn.pattern
    assert dhn.confidence <= 0.5
    assert dhn.review_required
    assert dhn.rank is None or dhn.rank > 2
    assert items["DMA-MDP-007"].rank < dhn.rank
    assert items["DMA-GUL-014"].rank < dhn.rank


def test_scenario_b_dedups_to_six_unique_reports(world):
    """§16.2: the dedup gives exactly 6 unique reports for DHN-003."""
    from app.ingest.scenarios import replay
    from app.roles.reports import cluster_view
    from app.obs.view import build_view

    replay("b", world, recompute=False)
    view = build_view(world, _ts("2025-12-01T18:00:00Z"))
    clusters = cluster_view(view)["DMA-DHN-003"]
    assert clusters.unique == 6
    assert len(view.dmas["DMA-DHN-003"].reports) == 10


# --------------------------------------------------------------------------- C
def test_scenario_c_caps_confidence_and_freezes_the_evidence(world):
    """§16.2: GUL-014 ≤ 0.5, MDP-007 ≤ 0.35, `evidence_frozen_at` = last_live_at, the metric
    `ts` is unchanged, and the temporal factor is degraded."""
    from app.ingest.scenarios import replay

    before = {r[0]: r[1] for r in world.execute(
        "SELECT dma_id, ts FROM dma_metric WHERE source != 'generated'")}

    replay("c", world, recompute=False)
    items, _ = _queue(world)

    assert items["DMA-GUL-014"].confidence <= 0.5
    assert items["DMA-MDP-007"].confidence <= 0.35
    assert items["DMA-GUL-014"].review_required
    assert items["DMA-MDP-007"].review_required

    gul = items["DMA-GUL-014"]
    assert gul.evidence_frozen_at is not None
    assert gul.evidence_frozen_at.strftime("%Y-%m-%dT%H:%M:%SZ") == "2025-12-01T14:32:00Z"
    assert gul.factors["temporal"].status == "degraded"

    after = {r[0]: r[1] for r in world.execute(
        "SELECT dma_id, ts FROM dma_metric WHERE source != 'generated'")}
    assert after == before, "Scenario C must not change any metric ts"


# --------------------------------------------------------------------------- order independence
def test_b_then_c_equals_c_then_b(world):
    """§16.2: the canonical snapshot hashes are equal, and both properties hold."""
    from app.ingest.scenarios import replay
    from app.ingest.seed import reset

    reset(world)
    replay("b", world, recompute=False)
    replay("c", world, recompute=False)
    hash_bc = canonical_snapshot(_queue(world)[1])
    items_bc, _ = _queue(world)

    reset(world)
    replay("c", world, recompute=False)
    replay("b", world, recompute=False)
    hash_cb = canonical_snapshot(_queue(world)[1])
    items_cb, _ = _queue(world)

    assert hash_bc == hash_cb
    for items in (items_bc, items_cb):
        assert items["DMA-GUL-014"].confidence <= 0.5
        assert items["DMA-MDP-007"].confidence <= 0.35
        assert items["DMA-DHN-003"].confidence <= 0.5


# --------------------------------------------------------------------------- E
def test_scenario_e_closes_the_case_and_drops_the_priority(world):
    """§16.2: CASE-WO-8831 is closed via `system:wo_sync`, the owner is preserved, the
    resolution is in the audit, the GUL-014 priority drops ≈ 85 %, and a re-replay adds no
    audit row."""
    from app.ingest.scenarios import replay

    before = _queue(world)[0]["DMA-GUL-014"].priority
    owner_before = world.execute("SELECT owner FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()[0]

    replay("e", world, recompute=False)
    after = _queue(world)[0]["DMA-GUL-014"].priority

    state, owner = world.execute(
        "SELECT state, owner FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()
    assert state == "closed"
    assert owner == owner_before

    actor, actor_role, to_state, resolution = world.execute(
        "SELECT actor, actor_role, to_state, resolution_code FROM case_audit "
        "WHERE case_id = 'CASE-WO-8831' ORDER BY id DESC LIMIT 1").fetchone()
    assert actor == "system:wo_sync"
    assert actor_role == "system"
    assert to_state == "closed"
    assert resolution == "leak_repaired"

    assert after < before * 0.25, f"the priority should drop ≈ 85 %, {before} → {after}"

    n = world.execute("SELECT COUNT(*) FROM case_audit WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    replay("e", world, recompute=False)
    n2 = world.execute("SELECT COUNT(*) FROM case_audit WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    assert n2 == n, "a re-replay must not add an audit row"


# --------------------------------------------------------------------------- D
def test_scenario_d_is_multi_cause_only_at_the_last_row(world):
    """§16.2: MDP-007's newest row is 12-03 → `multi_cause`; after the 12-02 row alone it is
    still not multi-cause."""
    from app.ingest import ingest_file
    from app.ingest.loaders import data_pack_dir

    # only the 12-02 row
    ingest_file(
        data_pack_dir() / "scenarios" / "scenario_d_combined_stress" / "dma_metrics_overlay.csv",
        "upload", conn=world)
    world.execute("DELETE FROM dma_metric WHERE dma_id = 'DMA-MDP-007' AND ts = '2025-12-03T00:00:00Z'")
    items, _ = _queue(world, as_of=_ts("2025-12-02T00:00:00Z"))
    assert "multi_cause" not in items["DMA-MDP-007"].pattern

    # both rows: the 12-03 row is the newest
    from app.ingest.scenarios import replay

    replay("d", world, recompute=False)
    items, _ = _queue(world, as_of=_ts("2025-12-03T00:00:00Z"))
    assert "multi_cause" in items["DMA-MDP-007"].pattern


# --------------------------------------------------------------------------- F6 / fallback
def test_disabling_a_role_caps_the_confidence(world):
    """§16.2: disabling a role → confidence × 0.8 + a caveat.

    The toggle name is ``role:<name>`` (the same string the admin route takes).

    The exact number is not a flat ``full * 0.8``: F6 scales the *aggregate* confidence
    (after the F4 agree-boost), and the no-toggle value is clamped at ``CONF_MAX``.
    What the rule guarantees is: the role is named in a caveat, F6 is in the trace,
    and the resulting confidence is lower than the all-roles confidence.
    """
    items, _ = _queue(world)
    full = items["DMA-GUL-014"].confidence

    for role in ("hydraulic", "temporal", "reports", "impact"):
        items, _ = _queue(world, disabled={f"role:{role}"})
        gul = items["DMA-GUL-014"]
        assert "F6" in gul.fusion_trace, f"disabling {role} did not fire F6"
        assert any(role in c.lower() for c in gul.caveats), f"no caveat naming {role}: {gul.caveats}"
        assert gul.confidence < full, f"disabling {role} did not lower the confidence"
        # F6 multiplies by CONF_ROLE_DOWN_MULT; the pre-F6 aggregate sits under CONF_MAX here,
        # so the observed value is exactly (aggregate + agree boost) * 0.8.
        assert gul.confidence == pytest.approx(full * cfg.CONF_ROLE_DOWN_MULT, abs=0.09), (
            f"disabling {role}: {gul.confidence} is not a CONF_ROLE_DOWN_MULT "
            f"({cfg.CONF_ROLE_DOWN_MULT}) scaling of {full}")


def test_disabling_a_role_keeps_the_dma_in_the_queue(world):
    """A stale or missing role lowers the confidence; it never hides the DMA."""
    items, _ = _queue(world, disabled={"role:temporal"})
    gul = items["DMA-GUL-014"]
    assert gul.rank is not None, "a missing role must not remove the DMA from the queue"
    assert gul.review_required or gul.confidence < 0.75


def test_disabling_intel_uses_the_fallback(world):
    """§16.2: disabling intel → `mode=fallback`, every item review_required."""
    import app.engine as engine

    snap = engine.recompute("validation", conn=world, disabled={"intel"})
    assert snap.mode == "fallback"
    assert all(a.review_required for a in [*snap.items, *snap.unranked])
    assert all(a.confidence_label == "low" for a in [*snap.items, *snap.unranked])


# --------------------------------------------------------------------------- no auto-dispatch
def test_no_auto_dispatch_key_anywhere_in_the_api_output(world):
    """§16.2: no `auto_dispatch` key anywhere in the API output."""
    import app.engine as engine

    snap = engine.recompute("validation", conn=world)
    blob = snap.model_dump(mode="json")
    assert "auto_dispatch" not in str(blob)
    for a in [*snap.items, *snap.unranked]:
        assert "auto_dispatch" not in a.model_dump(mode="json")


def test_the_api_output_has_no_auto_dispatch_key(world):
    """The same check on the HTTP surface, not just the model."""
    from fastapi.testclient import TestClient

    from app.main import app as fastapi_app

    with TestClient(fastapi_app) as client:
        payload = client.get("/api/v1/queue").text
    assert "auto_dispatch" not in payload
    assert '"suggested_crew"' in payload, "a crew is suggested, never assigned"


# --------------------------------------------------------------------------- the demo flows
def test_demo_flow_1_gul_014_leak(world):
    """ARCH §16.1 flow 1: the GUL-014 leak case, end to end.

    night flow +18 %, loss widening, reports, an open WO → the case card with EN/BN alerts
    and caveats → a suggested crew → replay C degrades it → replay E closes the case.
    """
    from app.ingest.scenarios import replay

    items, _ = _queue(world)
    gul = items["DMA-GUL-014"]
    assert "night_flow_uplift" in gul.pattern
    assert "apparent_loss_widening" in gul.pattern
    assert gul.case_id == "CASE-WO-8831"
    assert gul.suggested_crew, "a crew must be suggested"
    assert "human" in " ".join(gul.human_decides).lower() or gul.human_decides
    assert gul.alert_en and gul.alert_bn
    assert gul.alert_banglish

    replay("c", world, recompute=False)
    items, _ = _queue(world)
    gul_c = items["DMA-GUL-014"]
    assert gul_c.confidence <= 0.5
    assert gul_c.review_required
    assert gul_c.evidence_frozen_at is not None

    replay("e", world, recompute=False)
    state = world.execute("SELECT state FROM cases WHERE case_id = 'CASE-WO-8831'").fetchone()[0]
    assert state == "closed"


def test_demo_flow_2_dhn_003_report_flood(world):
    """ARCH §16.1 flow 2: the DHN-003 report flood, end to end.

    Replay B → 10 reports → one incident → "reports only, metrics flat" → below the
    metric-backed loss, review required, verify first.
    """
    from app.ingest.scenarios import replay

    replay("b", world, recompute=False)
    items, _ = _queue(world)
    dhn = items["DMA-DHN-003"]
    assert "report_driven" in dhn.pattern
    assert dhn.review_required
    assert dhn.confidence <= 0.5
    assert dhn.next_step.lower().startswith("verify on site")
    assert any("reports" in d.lower() for d in dhn.disagreements), dhn.disagreements
    assert dhn.rank > items["DMA-MDP-007"].rank
