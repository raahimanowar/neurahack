"""B-04 checks: committed snapshot fixtures for offline UI development."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.contracts import QueueSnapshot
from app.fixtures import NAMES, current, load

FIXTURES = Path(__file__).parent / "fixtures"


def test_all_fixtures_validate_against_the_contract():
    for name in NAMES:
        path = FIXTURES / f"snapshot_{name}.json"
        assert path.is_file(), name
        QueueSnapshot.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_fresh_fixture_has_the_two_metric_backed_leaks():
    snap = load("fresh")
    top2 = {item.dma_id for item in snap.items[:2]}
    assert top2 == {"DMA-MDP-007", "DMA-GUL-014"}
    assert all(item.confidence >= 0.75 for item in snap.items[:2])
    assert all(item.confidence_label == "high" for item in snap.items[:2])


def test_b_fixture_is_report_driven_and_low_confidence():
    snap = load("b")
    dhn = next(item for item in snap.items if item.dma_id == "DMA-DHN-003")
    assert "report_driven" in dhn.pattern
    assert dhn.review_required is True
    assert dhn.confidence <= 0.5
    assert dhn.rank > min(item.rank for item in snap.items if item.dma_id != "DMA-DHN-003")


def test_c_fixture_is_degraded_per_dma_with_frozen_evidence():
    snap = load("c")
    gul = next(item for item in snap.items if item.dma_id == "DMA-GUL-014")
    mdp = next(item for item in snap.items if item.dma_id == "DMA-MDP-007")
    assert gul.confidence <= 0.5 and mdp.confidence <= 0.35
    assert gul.evidence_frozen_at is not None and mdp.evidence_frozen_at is not None
    assert gul.factors["temporal"].status == "degraded"
    assert snap.roles["hydraulic"] == "degraded"


def test_fallback_fixture_has_no_auto_dispatch():
    snap = load("fallback")
    assert snap.mode == "fallback"
    assert all(item.review_required for item in snap.items)
    assert "auto_dispatch" not in json.dumps(snap.model_dump(mode="json"))


def test_current_flag_is_dev_only(monkeypatch):
    import app.fixtures as fixtures

    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", None)
    assert fixtures.current() is None
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", "b")
    assert fixtures.current().mode == "normal"


def test_unknown_fixture_name_is_rejected():
    with pytest.raises(ValueError):
        load("nope")
