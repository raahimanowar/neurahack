"""Tests for optional v1.1 operational context features (brief §6 Optional):

- Rainfall & surface-waterlogging advisory context (`GET /api/v1/rainfall`)
- Multi-shift crew scheduling sketch (`GET /api/v1/schedule`)
- Read-only synthetic asset topology graph (`GET /api/v1/assets/graph`)
"""

from __future__ import annotations

from pathlib import Path

from app import engine
from app.fusion.ranker import canonical_snapshot
from app.ingest import scenarios

ROOT = Path(__file__).resolve().parents[1]


def test_rainfall_context_all_and_single_dma_and_404(client):
    r = client.get("/api/v1/rainfall")
    assert r.status_code == 200
    assert "X-Policy-Version" in r.headers and "X-Snapshot-Version" in r.headers
    body = r.json()
    assert body["source"] == "synthetic_context"
    assert len(body["items"]) == 8
    assert all(it["source"] == "synthetic_context" for it in body["items"])

    one = client.get("/api/v1/rainfall?dma_id=DMA-DHN-003")
    assert one.status_code == 200
    dhn = one.json()["items"][0]
    assert dhn["dma_id"] == "DMA-DHN-003"
    assert dhn["rain_24h_mm"] > 0
    assert dhn["status"] == "localized_pooling"

    assert client.get("/api/v1/rainfall?dma_id=DMA-XXX-999").status_code == 404


def test_rainfall_correlates_scenario_b_waterlogging_report(client):
    before = canonical_snapshot(engine.current())
    assert client.post("/api/v1/scenarios/b/replay").status_code == 200
    r = client.get("/api/v1/rainfall?dma_id=DMA-DHN-003")
    assert r.status_code == 200
    dhn = r.json()["items"][0]
    assert "RPT-B-0006" in dhn["waterlogging_reports"]
    assert "waterlogging" in dhn["advisory"].lower()
    # Confirm Scenario B still yields calibrated DHN-003 outcome (rainfall is advisory only).
    q = client.get("/api/v1/queue").json()
    dhn_q = next(x for x in q["items"] if x["dma_id"] == "DMA-DHN-003")
    assert dhn_q["confidence"] <= 0.5 and dhn_q["review_required"] is True
    assert before != canonical_snapshot(engine.current())


def test_crew_schedule_sketch_current_and_next_shift_and_no_auto_dispatch(client):
    # Fresh state: CREW-N1 takes MDP-007 and GUL-014 (2/2), CREW-N2 shown as busy.
    r = client.get("/api/v1/schedule")
    assert r.status_code == 200
    body = r.json()
    assert body["suggestion_only"] is True
    assert "auto_dispatch" not in r.text
    shifts = {s["id"]: s for s in body["shifts"]}
    assert len(shifts["current"]["slots"]) == 2
    assert {sl["dma_id"] for sl in shifts["current"]["slots"]} == {"DMA-MDP-007", "DMA-GUL-014"}
    assert all(sl["crew_id"] == "CREW-N1" and sl["status"] == "suggested" for sl in shifts["current"]["slots"])
    assert any(bc["crew_id"] == "CREW-N2" for bc in shifts["current"]["busy_crews"])

    # Replay B adds DHN-003 acoustic verify -> overflows night shift onto next day shift CREW-D1.
    assert client.post("/api/v1/scenarios/b/replay").status_code == 200
    r2 = client.get("/api/v1/schedule")
    assert r2.status_code == 200
    shifts2 = {s["id"]: s for s in r2.json()["shifts"]}
    assert len(shifts2["current"]["slots"]) == 2
    next_dmas = [sl["dma_id"] for sl in shifts2["next"]["slots"]]
    assert "DMA-DHN-003" in next_dmas
    dhn_slot = next(sl for sl in shifts2["next"]["slots"] if sl["dma_id"] == "DMA-DHN-003")
    assert dhn_slot["crew_id"] == "CREW-D1"
    assert dhn_slot["status"] == "suggested"


def test_asset_graph_is_read_only_and_reflects_live_sensor_status(client):
    full = client.get("/api/v1/assets/graph")
    assert full.status_code == 200
    fb = full.json()
    assert fb["read_only"] is True
    assert fb["counts"]["dmas"] == 8
    assert fb["counts"]["valves"] == 8
    assert fb["counts"]["sensors"] == 3
    assert fb["counts"]["critical_sites"] == 5
    assert all(n["controllable"] is False for n in fb["nodes"])

    # Single DMA view for GUL-014
    one = client.get("/api/v1/assets/graph?dma_id=DMA-GUL-014")
    assert one.status_code == 200
    gb = one.json()
    kinds = {n["kind"] for n in gb["nodes"]}
    assert {"source", "valve", "dma", "sensor", "critical_site"} <= kinds

    # Replay C -> sensor SNS-GUL-14A becomes stale and DMA-GUL-014 marked degraded in asset graph.
    scenarios.replay("c")
    engine.recompute("test:c")
    after_c = client.get("/api/v1/assets/graph?dma_id=DMA-GUL-014").json()
    sensor = next(n for n in after_c["nodes"] if n["kind"] == "sensor")
    dma_node = next(n for n in after_c["nodes"] if n["kind"] == "dma")
    assert sensor["meta"]["feed_status"] == "stale"
    assert dma_node["meta"]["degraded"] is True

    assert client.get("/api/v1/assets/graph?dma_id=DMA-XXX-999").status_code == 404


def test_optional_panels_wired_in_command_ui_with_safe_wording():
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "web" / "js" / "command.js").read_text(encoding="utf-8")
    for marker in ("Asset graph", "Crew schedule", "Rainfall", "Read-only synthetic topology", "suggested only"):
        assert marker in index
    for endpoint in ("/rainfall", "/schedule", "/assets/graph"):
        assert endpoint in script
    assert "auto_dispatch" not in script
    for banned in ("confirmed leak", "theft", "illegal", "fraud", "culprit"):
        assert banned not in (index + script).lower()
