"""A-24 — the offline evaluation harness (ARCHITECTURE.md §16.2; CONTEXT.md §13.1 #4).

The harness must:

- reproduce the §6.6 calibration table;
- measure the dedup sensitivity (6 unique reports at the configured threshold);
- score the queue against the ground truth **without** the roles ever seeing the ground truth;
- apply the holdout on a temporary copy and flag BRD-005 while UTT-011 stays low;
- keep the production path free of holdout rows.
"""

from __future__ import annotations

import pytest

from eval import run_all


# --------------------------------------------------------------------------- calibration
def test_calibration_table_matches_the_architecture():
    """Every §6.6 case still measures the same numbers (ARCH §6.6)."""
    rows = {r.case: r for r in run_all.calibration()}

    mdp = rows["Fresh MDP-007"]
    assert mdp.rank == 1
    assert mdp.confidence >= 0.75
    assert "night_flow_uplift" in mdp.pattern

    gul = rows["Fresh GUL-014"]
    assert gul.rank == 2
    assert gul.confidence >= 0.75

    dhn = rows["B DHN-003"]
    assert dhn.rank is not None and dhn.rank > 2, "DHN-003 must rank below MDP-007 and GUL-014"
    assert dhn.confidence <= 0.5
    assert dhn.review

    c_gul = rows["C GUL-014"]
    assert c_gul.confidence <= 0.5 and c_gul.review
    c_mdp = rows["C MDP-007"]
    assert c_mdp.confidence <= 0.35 and c_mdp.review

    jtr = rows["A JTR-002"]
    assert jtr.rank is None, "the billing artifact is unranked"

    e_gul = rows["E GUL-014"]
    assert e_gul.priority < 0.1, f"E GUL priority is {e_gul.priority}, expected ≈ 0.08"


# --------------------------------------------------------------------------- dedup
def test_dedup_sensitivity_gives_six_at_the_configured_threshold():
    rows = {d["threshold"]: d["unique"] for d in run_all.dedup_sensitivity()}
    assert rows[0.8] == 6, f"the configured threshold gives {rows[0.8]} unique reports, expected 6"
    # F3 needs >= 3 unique reports, so it must hold across the plausible range
    assert rows[0.7] >= 3
    assert rows[0.9] >= 3


def test_dedup_threshold_is_monotonic():
    """More reports collapse as the similarity threshold rises (fewer unique reports)."""
    rows = sorted(run_all.dedup_sensitivity(), key=lambda d: d["threshold"])
    counts = [d["unique"] for d in rows]
    assert counts == sorted(counts), counts


# --------------------------------------------------------------------------- ground truth
def test_ground_truth_scoring():
    w = run_all.build()
    try:
        gt = run_all.ground_truth(w)
    finally:
        run_all.close(w)
    assert gt["top3"][:2] == ["DMA-MDP-007", "DMA-GUL-014"]
    assert not gt["artifact_flagged"], f"the artifact was ranked as a leak: {gt['artifact_flagged']}"
    assert gt["precision"] > 0
    assert "DMA-GUL-014" in gt["hits"]


def test_the_billing_artifact_is_not_a_current_artifact():
    """The 11-30 billing batch is history; the newest 12-01 row is normal."""
    w = run_all.build()
    try:
        gt = run_all.ground_truth(w)
    finally:
        run_all.close(w)
    assert "DMA-DHN-003" not in gt["tags"], (
        "DHN-003's newest observation carries no ground-truth tag; the historical "
        "billing batch must not be treated as the current state")


# --------------------------------------------------------------------------- holdout
def test_holdout_flags_the_injected_dma():
    ho = run_all.holdout()
    assert ho["injected_present"], "the injected DMA is not in the queue"
    assert ho["injected_priority"] > 0, "the injected DMA has priority 0"
    assert "night_flow_uplift" in ho["injected_pattern"], ho["injected_pattern"]


def test_holdout_negative_control_stays_low():
    ho = run_all.holdout()
    assert ho["control_present"]
    assert not ho["control_in_top"], "the negative control reached the top 3"
    assert ho["control_priority"] < ho["injected_priority"]


def test_holdout_is_excluded_from_the_production_view():
    """The holdout rows must never reach the production observation model."""
    from datetime import datetime, UTC

    from app.obs.view import build_view

    w = run_all.build()
    try:
        run_all.inject_holdout(w.conn)
        w.as_of = datetime(2025, 12, 2, tzinfo=UTC)
        prod = build_view(w.conn, w.as_of)
        hold = build_view(w.conn, w.as_of, include_holdout=True)
        assert prod.dmas["DMA-BRD-005"].newest.ts != "2025-12-02T00:00:00Z"
        assert hold.dmas["DMA-BRD-005"].newest.ts == "2025-12-02T00:00:00Z"
    finally:
        run_all.close(w)


def test_the_roles_never_read_the_ground_truth():
    """AGENTS.md §1: ``ground_truth_tag`` must not appear in the role or fusion code."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for sub in ("roles", "fusion"):
        for f in (root / "app" / sub).rglob("*.py"):
            text = f.read_text(encoding="utf-8")
            assert "ground_truth" not in text, f"{f} mentions ground_truth"
            assert "metrics_eval" not in text, f"{f} mentions metrics_eval"


# --------------------------------------------------------------------------- invariants + report
def test_harness_invariants_all_pass():
    assert run_all.check() == []


def test_results_markdown_renders():
    text = run_all.render()
    assert "# Evaluation results" in text
    assert "Calibration" in text
    assert "Per-role pattern evidence" in text
    assert "dedup sensitivity" in text.lower()
    assert "precision" in text.lower()
    assert "Holdout" in text
