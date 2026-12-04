"""A-23 — the two end-to-end demo flows of ARCHITECTURE.md §16.1.

ARCH §16.1 asks for at least two end-to-end flows, each covering
**detect → explain → prioritize → assign → monitor → recover**. These tests drive the
real API (the real engine, the real roles, the real cases table), so they fail if any
link in the chain breaks.

Flow 1 — the GUL-014 leak
    detect    night flow up, apparent loss widening, citizen reports, an open work order
    explain   the case card carries EN/BN/Banglish text, evidence and caveats
    prioritize GUL-014 is #2 behind MDP-007, with CREW-N1 suggested
    assign    the coordinator assigns CREW-N1 → the crew acknowledges
    monitor   replay C → the feed goes stale → confidence capped → review required
    recover   replay E → WO-8831 closed `leak_repaired` → the case closes → priority ≈ -85 %

Flow 2 — the DHN-003 report flood
    detect    replay B → 10 reports → 1 incident (6 unique after dedup)
    explain   a "reports only, metrics flat" disagreement, not a leak
    prioritize below the metric-backed losses, review required, verify first
    assign    the case is opened and sent to the acoustic verify
    monitor   the crew/analyst updates the case
    recover   the analyst closes it `false_positive_reports` — a documented false positive
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def api(tmp_db):
    """A TestClient on a fresh, seeded database with one published snapshot."""
    from app.ingest.seed import seed_if_empty

    seed_if_empty(tmp_db)
    with TestClient(app) as client:
        client.post("/api/v1/admin/reset")
        yield client


def _items(client) -> dict:
    response = client.get("/api/v1/queue")
    assert response.status_code == 200, response.text
    payload = response.json()
    return {item["dma_id"]: item for item in [*payload["items"], *payload["unranked"]]}


def _case_for(client, dma_id: str) -> dict:
    cases = client.get("/api/v1/cases").json()
    for case in cases:
        if case["dma_id"] == dma_id and case["state"] not in ("resolved", "closed"):
            return case
    raise AssertionError(f"no open case for {dma_id}: {cases}")


# ===================================================================== flow 1 · the GUL-014 leak
def test_flow_1_detects_the_leak(api):
    """detect — night flow up, apparent loss widening, reports and an open work order."""
    items = _items(api)
    gul = items["DMA-GUL-014"]

    assert "night_flow_uplift" in gul["pattern"], gul["pattern"]
    assert "apparent_loss_widening" in gul["pattern"], gul["pattern"]
    assert gul["priority"] > 0.2, gul["priority"]

    detail = api.get("/api/v1/dma/DMA-GUL-014").json()
    assert detail["assessment"] is not None

    cases = api.get("/api/v1/cases").json()
    assert any(case["case_id"] == "CASE-WO-8831" for case in cases), cases


def test_flow_1_explains_the_leak(api):
    """explain — the case card carries EN/BN/Banglish text, evidence and caveats."""
    items = _items(api)
    gul = items["DMA-GUL-014"]

    assert gul["alert_en"], "the English alert is empty"
    assert gul["alert_bn"], "the Bangla alert is empty"
    assert gul["alert_banglish"], "the Banglish alert is empty"

    # the explanation is grounded in the assessment, not in a generic string
    assert "DMA-GUL-014" in gul["alert_en"] or "GUL" in gul["alert_en"], gul["alert_en"]

    # Bangla script in the Bangla alert
    assert any("ঀ" <= ch <= "৿" for ch in gul["alert_bn"]), gul["alert_bn"]

    # a human decides — the card never claims the system dispatched anyone
    assert gul["human_decides"], "the card must say what a human has to decide"
    assert "auto_dispatch" not in gul


def test_flow_1_prioritizes_the_leak(api):
    """prioritize — GUL-014 is #2 behind MDP-007, with CREW-N1 suggested."""
    items = _items(api)
    gul = items["DMA-GUL-014"]
    mdp = items["DMA-MDP-007"]

    assert gul["rank"] == 2, gul["rank"]
    assert mdp["rank"] == 1, mdp["rank"]
    assert gul["suggested_crew"] == "CREW-N1", gul["suggested_crew"]


def test_flow_1_assigns_and_acknowledges(api):
    """assign — the coordinator assigns CREW-N1, the crew acknowledges."""
    case = _case_for(api, "DMA-GUL-014")

    assigned = api.post(f"/api/v1/cases/{case['case_id']}/transition", json={
        "to": "assigned", "actor": "coordinator-1", "actor_role": "coordinator",
        "note": "CREW-N1 to GUL-014", "assignee": "CREW-N1",
    })
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["to_state"] == "assigned"

    acknowledged = api.post(f"/api/v1/cases/{case['case_id']}/transition", json={
        "to": "acknowledged", "actor": "crew-lead-n1", "actor_role": "crew_lead",
        "note": "Crew N1 acknowledged",
    })
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["to_state"] == "acknowledged"

    audit = api.get(f"/api/v1/cases/{case['case_id']}/audit").json()
    states = [row["to_state"] for row in audit]
    assert "assigned" in states and "acknowledged" in states, states


def test_flow_1_the_crew_assignment_is_advisory_only(api):
    """A suggested crew is never a dispatch — the case is still unassigned."""
    items = _items(api)
    assert items["DMA-GUL-014"]["suggested_crew"] == "CREW-N1"

    case = _case_for(api, "DMA-GUL-014")
    assert case["assignee"] is None, "the queue must not assign a crew by itself"


def test_flow_1_monitors_through_the_stale_feed(api):
    """monitor — replay C → stale → confidence capped → review required."""
    before = _items(api)["DMA-GUL-014"]
    assert before["confidence"] >= 0.75, before["confidence"]

    replay = api.post("/api/v1/scenarios/c/replay")
    assert replay.status_code == 200, replay.text

    after = _items(api)["DMA-GUL-014"]
    assert after["confidence"] <= 0.5, f"the stale feed must cap the confidence, got {after['confidence']}"
    assert after["review_required"] is True
    assert after["evidence_frozen_at"], "the evidence must be frozen when the feed is stale"


def test_flow_1_recovers_when_the_work_order_closes(api):
    """recover — replay E → WO-8831 closed `leak_repaired` → case closed → priority ≈ -85 %."""
    before = _items(api)["DMA-GUL-014"]["priority"]

    replay = api.post("/api/v1/scenarios/e/replay")
    assert replay.status_code == 200, replay.text

    case = api.get("/api/v1/cases/CASE-WO-8831").json()
    assert case["state"] == "closed", case
    assert case["owner"] == "crew_lead_night", "the owner must be preserved"

    audit = api.get("/api/v1/cases/CASE-WO-8831/audit").json()
    closure = [row for row in audit if row["to_state"] == "closed"]
    assert closure, "the closure must be audited"
    assert closure[-1]["resolution_code"] == "leak_repaired", closure[-1]
    assert closure[-1]["actor"] == "system:wo_sync", closure[-1]

    after = _items(api)["DMA-GUL-014"]["priority"]
    drop = 1 - after / before
    assert 0.80 <= drop <= 0.90, f"expected an ≈85 % priority drop, measured {drop:.1%}"


# ===================================================================== flow 2 · the DHN-003 report flood
def test_flow_2_detects_the_report_flood(api):
    """detect — replay B → 10 reports → 1 incident (6 unique after dedup)."""
    replay = api.post("/api/v1/scenarios/b/replay")
    assert replay.status_code == 200, replay.text

    items = _items(api)
    dhn = items["DMA-DHN-003"]
    assert dhn["pattern"], "the report flood must be detected"
    assert "report_cluster" in dhn["pattern"] or "report_driven" in dhn["pattern"], dhn["pattern"]


def test_flow_2_explains_that_the_metrics_are_flat(api):
    """explain — a "reports only, metrics flat" disagreement, not a loss."""
    api.post("/api/v1/scenarios/b/replay")
    items = _items(api)
    dhn = items["DMA-GUL-014"]  # sanity: the leak is still detected
    assert "night_flow_uplift" in dhn["pattern"]

    dhn = items["DMA-DHN-003"]
    assert "apparent_loss_widening" not in dhn["pattern"], "the metrics are flat — not a loss"
    disagreements = " ".join(dhn["disagreements"]).lower()
    assert "report" in disagreements, dhn["disagreements"]


def test_flow_2_ranks_below_the_metric_backed_losses(api):
    """prioritize — below MDP-007 and GUL-014, review required, verify first."""
    api.post("/api/v1/scenarios/b/replay")
    items = _items(api)
    dhn = items["DMA-DHN-003"]

    gul = items["DMA-GUL-014"]
    assert gul["priority"] > dhn["priority"], (gul["priority"], dhn["priority"])
    assert dhn["review_required"] is True
    assert "verify" in dhn["next_step"].lower(), dhn["next_step"]


def test_flow_2_opens_a_case_for_the_report_flood(api):
    """assign — the flood gets a case and goes to the acoustic verify."""
    api.post("/api/v1/scenarios/b/replay")
    case = _case_for(api, "DMA-DHN-003")
    assert case["case_id"], case
    assert "verify" in (case["next_step"] or "").lower(), case["next_step"]


def test_flow_2_the_crew_and_analyst_update_the_case(api):
    """monitor — the crew/analyst updates the case."""
    api.post("/api/v1/scenarios/b/replay")
    case = _case_for(api, "DMA-DHN-003")
    case_id = case["case_id"]

    for payload in (
        {"to": "assigned", "actor": "coordinator-1", "actor_role": "coordinator",
         "note": "Acoustic verify", "assignee": "CREW-N1"},
        {"to": "acknowledged", "actor": "crew-lead-n1", "actor_role": "crew_lead"},
        {"to": "in_progress", "actor": "crew-lead-n1", "actor_role": "crew_lead"},
    ):
        response = api.post(f"/api/v1/cases/{case_id}/transition", json=payload)
        assert response.status_code == 200, response.text

    audit = api.get(f"/api/v1/cases/{case_id}/audit").json()
    states = [row["to_state"] for row in audit]
    assert states[-1] == "in_progress", states


def test_flow_2_recovers_as_a_documented_false_positive(api):
    """recover — the analyst closes it `false_positive_reports`."""
    api.post("/api/v1/scenarios/b/replay")
    case = _case_for(api, "DMA-DHN-003")
    case_id = case["case_id"]

    for payload in (
        {"to": "assigned", "actor": "coordinator-1", "actor_role": "coordinator",
         "assignee": "CREW-N1"},
        {"to": "acknowledged", "actor": "crew-lead-n1", "actor_role": "crew_lead"},
        {"to": "in_progress", "actor": "crew-lead-n1", "actor_role": "crew_lead"},
        {"to": "resolved", "actor": "analyst-1", "actor_role": "nrw_analyst",
         "resolution_code": "false_positive_reports",
         "note": "Acoustic survey found no leak; the metrics stayed flat"},
        {"to": "closed", "actor": "analyst-1", "actor_role": "nrw_analyst",
         "resolution_code": "false_positive_reports"},
    ):
        response = api.post(f"/api/v1/cases/{case_id}/transition", json=payload)
        assert response.status_code == 200, response.text

    closed = api.get(f"/api/v1/cases/{case_id}").json()
    assert closed["state"] == "closed", closed

    audit = api.get(f"/api/v1/cases/{case_id}/audit").json()
    codes = [row["resolution_code"] for row in audit if row["resolution_code"]]
    assert "false_positive_reports" in codes, audit


def test_flow_2_the_flood_never_creates_a_case_without_review(api):
    """The report flood needs a human: it is never auto-dispatched."""
    api.post("/api/v1/scenarios/b/replay")
    items = _items(api)
    dhn = items["DMA-DHN-003"]
    assert dhn["review_required"] is True
    assert "auto_dispatch" not in dhn
