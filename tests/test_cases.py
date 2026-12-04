"""B-05 checks: case state machine, audit and work-order sync."""

from __future__ import annotations

import pytest

from app.cases.service import case_summary, ensure_auto_cases, seed_cases, transition
from app.cases.wo_sync import sync_work_order
from app.fixtures import load

WO_ROWS = [
    ("WO-8831", "DMA-GUL-014", "open", "crew_lead_night"),
    ("WO-9012", "DMA-MDP-007", "assigned", "zone_engineer_mirpur"),
    ("WO-9100", "DMA-DHN-003", "open", None),
    ("WO-9155", "DMA-JTR-002", "open", None),
]
DMAS = [row[1] for row in WO_ROWS]


def _seed_work_orders(conn):
    for dma_id in DMAS:
        conn.execute(
            "INSERT OR IGNORE INTO dma(dma_id, name, zone_code, centroid_lat, centroid_lon, "
            "population_est, pipe_km_est) VALUES(?,?,?,?,?,?,?)",
            (dma_id, dma_id, dma_id[4:7], 23.75, 90.37, 40000, 15.0),
        )
    for wo_id, dma_id, status, role in WO_ROWS:
        conn.execute(
            "INSERT INTO work_order(wo_id, dma_id, opened_at, type, status, priority_hint, "
            "sla_hours_remaining, assignee_role, source) VALUES(?,?,?,?,?,?,?,?,?)",
            (wo_id, dma_id, "2025-11-18T08:00:00Z", "suspected_leak", status, "high",
             36.0, role, "sample"),
        )


def test_seed_cases_creates_four_and_is_idempotent(tmp_db):
    _seed_work_orders(tmp_db)
    assert seed_cases(tmp_db) == 4
    assert seed_cases(tmp_db) == 0
    rows = tmp_db.execute("SELECT case_id, owner, state FROM cases ORDER BY case_id").fetchall()
    assert [row["case_id"] for row in rows] == [
        "CASE-WO-8831", "CASE-WO-9012", "CASE-WO-9100", "CASE-WO-9155"
    ]
    gul = next(row for row in rows if row["case_id"] == "CASE-WO-8831")
    assert gul["owner"] == "crew_lead_night"
    assert gul["state"] == "new"


def test_transition_permissions_and_resolution(tmp_db):
    _seed_work_orders(tmp_db)
    seed_cases(tmp_db)
    case = "CASE-WO-8831"

    with pytest.raises(ValueError, match="invalid transition"):
        transition(tmp_db, case, to="closed", actor="coordinator", actor_role="coordinator",
                   resolution_code="leak_repaired")

    audit = transition(tmp_db, case, to="assigned", actor="coordinator",
                       actor_role="coordinator", assignee="CREW-N1")
    with pytest.raises(ValueError, match="cannot move"):
        transition(tmp_db, case, to="acknowledged", actor="coordinator",
                   actor_role="coordinator")
    assert audit.from_state == "new" and audit.to_state == "assigned"
    transition(tmp_db, case, to="acknowledged", actor="lead", actor_role="crew_lead")
    transition(tmp_db, case, to="in_progress", actor="lead", actor_role="crew_lead")
    with pytest.raises(ValueError, match="resolution_code"):
        transition(tmp_db, case, to="resolved", actor="lead", actor_role="crew_lead")
    transition(tmp_db, case, to="resolved", actor="lead", actor_role="crew_lead",
               resolution_code="leak_repaired")
    summary = case_summary(tmp_db, "DMA-GUL-014")
    assert summary.state == "resolved"
    assert summary.assignee == "CREW-N1"
    assert tmp_db.execute("SELECT COUNT(*) FROM case_audit WHERE case_id = ?", (case,)).fetchone()[0] == 5


def test_wo_sync_closes_case_preserves_owner_and_is_idempotent(tmp_db):
    _seed_work_orders(tmp_db)
    seed_cases(tmp_db)
    update = {
        "status": "closed",
        "closed_at": "2025-12-01T20:15:00Z",
        "resolution_code": "leak_repaired",
        "notes": "Acoustic survey confirmed joint leak; clamped.",
        "previous_status": "open",
    }
    audit = sync_work_order(tmp_db, "WO-8831", update)
    assert audit is not None and audit.actor == "system:wo_sync"
    assert audit.to_state == "closed" and audit.resolution_code == "leak_repaired"

    wo = tmp_db.execute("SELECT * FROM work_order WHERE wo_id='WO-8831'").fetchone()
    assert wo["status"] == "closed"
    assert wo["closed_at"] == "2025-12-01T20:15:00Z"
    assert wo["assignee_role"] == "crew_lead_night"  # owner preserved
    case = tmp_db.execute("SELECT * FROM cases WHERE case_id='CASE-WO-8831'").fetchone()
    assert case["state"] == "closed"
    assert case["owner"] == "crew_lead_night"

    before = tmp_db.execute("SELECT COUNT(*) FROM case_audit WHERE case_id='CASE-WO-8831'").fetchone()[0]
    assert sync_work_order(tmp_db, "WO-8831", update) is None
    after = tmp_db.execute("SELECT COUNT(*) FROM case_audit WHERE case_id='CASE-WO-8831'").fetchone()[0]
    assert before == after


def test_auto_cases_are_top_three_and_one_per_dma(tmp_db):
    _seed_work_orders(tmp_db)
    seed_cases(tmp_db)
    created = ensure_auto_cases(tmp_db, load("fresh"))
    assert created == []
    tmp_db.execute("DELETE FROM case_audit")
    tmp_db.execute("DELETE FROM cases")
    created = ensure_auto_cases(tmp_db, load("fresh"))
    assert len(created) == 2
    assert ensure_auto_cases(tmp_db, load("fresh")) == []


def test_every_transition_logs_case_transition_incl_wo_sync(tmp_db, monkeypatch):
    """B-18: user transitions and the work-order sync both log `case.transition`."""
    import app.cases.service as service

    seen = []
    monkeypatch.setattr(service.log, "info", lambda msg, extra=None: seen.append((msg, extra)))
    _seed_work_orders(tmp_db)
    seed_cases(tmp_db)
    transition(tmp_db, "CASE-WO-9100", to="assigned", actor="R. Ahmed",
               actor_role="coordinator", assignee="CREW-N1")
    sync_work_order(tmp_db, "WO-8831", {"status": "closed", "resolution_code": "leak_repaired"})
    lines = [msg for msg, extra in seen if extra and extra.get("event") == "case.transition"]
    assert "CASE-WO-9100: new → assigned by coordinator" in lines
    assert "CASE-WO-8831: new → closed by system (leak_repaired)" in lines
