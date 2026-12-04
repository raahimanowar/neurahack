"""B-09 checks: case routes, role permissions and audit CSV."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.cases.service import seed_cases
from app.main import app


def _seed(tmp_db):
    for dma_id in ("DMA-GUL-014", "DMA-MDP-007"):
        tmp_db.execute(
            "INSERT OR IGNORE INTO dma(dma_id, name, zone_code, centroid_lat, centroid_lon) "
            "VALUES(?,?,?,?,?)", (dma_id, dma_id, dma_id[4:7], 23.75, 90.37),
        )
    tmp_db.execute(
        "INSERT INTO work_order(wo_id, dma_id, opened_at, type, status, source) "
        "VALUES('WO-8831','DMA-GUL-014','2025-11-18T08:00:00Z','suspected_leak','open','sample')"
    )
    seed_cases(tmp_db)


def test_case_list_get_and_transition(tmp_db):
    _seed(tmp_db)
    client = TestClient(app)
    cases = client.get("/api/v1/cases").json()
    assert [case["case_id"] for case in cases] == ["CASE-WO-8831"]
    assert cases[0]["owner"] == "control_room"

    response = client.post(
        "/api/v1/cases/CASE-WO-8831/transition",
        json={"to": "assigned", "actor": "R. Ahmed", "actor_role": "coordinator",
              "assignee": "CREW-N1", "note": "send night acoustic crew"},
    )
    assert response.status_code == 200
    assert response.json()["to_state"] == "assigned"
    assert client.get("/api/v1/cases/CASE-WO-8831").json()["assignee"] == "CREW-N1"


def test_role_and_transition_errors(tmp_db):
    _seed(tmp_db)
    client = TestClient(app)
    bad_role = client.post(
        "/api/v1/cases/CASE-WO-8831/transition",
        json={"to": "assigned", "actor": "analyst", "actor_role": "nrw_analyst"},
    )
    assert bad_role.status_code == 403
    bad_state = client.post(
        "/api/v1/cases/CASE-WO-8831/transition",
        json={"to": "closed", "actor": "R. Ahmed", "actor_role": "coordinator",
              "resolution_code": "leak_repaired"},
    )
    assert bad_state.status_code == 409
    missing = client.post(
        "/api/v1/cases/CASE-NOPE/transition",
        json={"to": "assigned", "actor": "a", "actor_role": "coordinator"},
    )
    assert missing.status_code == 404


def test_audit_json_and_csv_include_actor_role(tmp_db):
    _seed(tmp_db)
    client = TestClient(app)
    client.post(
        "/api/v1/cases/CASE-WO-8831/transition",
        json={"to": "assigned", "actor": "R. Ahmed", "actor_role": "coordinator",
              "assignee": "CREW-N1"},
    )
    rows = client.get("/api/v1/cases/CASE-WO-8831/audit").json()
    assert rows and all("actor" in row and "actor_role" in row for row in rows)
    assert any(row["actor_role"] == "coordinator" for row in rows)

    csv_response = client.get("/api/v1/cases/CASE-WO-8831/audit.csv")
    assert csv_response.status_code == 200
    assert "actor_role" in csv_response.text
    assert "R. Ahmed" in csv_response.text


def test_full_role_flow_writes_one_audit_row_per_step(tmp_db):
    """DEMO flow: coordinator assigns, crew lead acknowledges/starts/resolves, coordinator closes."""
    _seed(tmp_db)
    client = TestClient(app)
    steps = [
        ("assigned", "R. Ahmed", "coordinator", None),
        ("acknowledged", "S. Karim", "crew_lead", None),
        ("in_progress", "S. Karim", "crew_lead", None),
        ("resolved", "S. Karim", "crew_lead", "leak_repaired"),
        ("closed", "R. Ahmed", "coordinator", "leak_repaired"),
    ]
    for to, actor, role, code in steps:
        body = {"to": to, "actor": actor, "actor_role": role, "resolution_code": code}
        if to == "assigned":
            body["assignee"] = "CREW-N1"
        response = client.post("/api/v1/cases/CASE-WO-8831/transition", json=body)
        assert response.status_code == 200, (to, response.json())
    audit = client.get("/api/v1/cases/CASE-WO-8831/audit").json()
    assert [row["to_state"] for row in audit][1:] == [s[0] for s in steps]
    assert [row["actor_role"] for row in audit][1:] == [s[2] for s in steps]
    case = client.get("/api/v1/cases/CASE-WO-8831").json()
    assert case["state"] == "closed" and case["owner"] == "control_room" and case["assignee"] == "CREW-N1"
    # a closed case accepts nothing more, and no audit row is added by a refused call
    assert client.post("/api/v1/cases/CASE-WO-8831/transition", json={
        "to": "escalated", "actor": "R. Ahmed", "actor_role": "coordinator"}).status_code == 409
    assert len(client.get("/api/v1/cases/CASE-WO-8831/audit").json()) == len(audit)


def test_unknown_fields_and_auto_dispatch_are_refused(tmp_db):
    """Crew assignment is a human action: there is no auto_dispatch field anywhere."""
    _seed(tmp_db)
    client = TestClient(app)
    response = client.post("/api/v1/cases/CASE-WO-8831/transition", json={
        "to": "assigned", "actor": "x", "actor_role": "coordinator", "auto_dispatch": True})
    assert response.status_code == 422
    import re
    from pathlib import Path

    field = re.compile(r"""auto_dispatch\s*[:=]|["']auto_dispatch["']|auto_dispatch\s+(BOOLEAN|INTEGER|TEXT)""")
    root = Path(__file__).resolve().parents[1]
    for folder in ("app", "web"):
        for path in (root / folder).rglob("*"):
            if path.suffix in {".py", ".js", ".html", ".sql"}:
                assert not field.search(path.read_text(encoding="utf-8")), path
