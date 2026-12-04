"""B-10 / B-11 checks: admin token rules, toggles, read-only guard, clock, replay, CLI."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

import app.fixtures as fixtures
from app import cli, runtime, state
from app.main import app

TOKEN = "test-token-123"


@pytest.fixture(autouse=True)
def _clean_state(tmp_db, monkeypatch):
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", None)
    state.restore()
    yield
    state.restore()


@pytest.fixture()
def client():
    return TestClient(app)


def test_admin_disabled_without_token(client, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    response = client.post("/api/v1/admin/fail/intel", headers={"X-Admin-Token": "x"})
    assert response.status_code == 503
    assert "admin disabled" in response.json()["detail"]


def test_wrong_or_missing_token_is_401(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    assert client.post("/api/v1/admin/restore").status_code == 401
    assert client.post("/api/v1/admin/restore", headers={"X-Admin-Token": "nope"}).status_code == 401


def test_toggle_restore_and_unknown_target(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    headers = {"X-Admin-Token": TOKEN}
    response = client.post("/api/v1/admin/fail/role:hydraulic", headers=headers)
    assert response.status_code == 200
    assert response.json()["toggles"] == ["role:hydraulic"]
    assert client.get("/health").json()["toggles"] == ["role:hydraulic"]
    assert client.post("/api/v1/admin/fail/role:magic", headers=headers).status_code == 404
    assert client.post("/api/v1/admin/restore", headers=headers).json()["toggles"] == []


def test_toggle_triggers_a_recompute(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    calls = []
    monkeypatch.setattr(runtime, "recompute", lambda reason, conn=None: calls.append(reason))
    client.post("/api/v1/admin/fail/intel", headers={"X-Admin-Token": TOKEN})
    assert calls == ["admin:fail:intel"]


def test_the_mode_and_the_toggles_always_describe_the_same_generation(client, monkeypatch, seeded_db):
    """The snapshot is the single source of truth for the state it was computed in.

    The live toggle set changes the moment the toggle is applied, while the published
    snapshot only changes when the recompute finishes. Reporting the live set next to the
    snapshot's mode would show "intel disabled" beside "mode: normal" for the duration of
    the recompute, so both come from the snapshot.
    """
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    headers = {"X-Admin-Token": TOKEN}
    import app.engine as engine
    engine.recompute("boot", conn=seeded_db)

    client.post("/api/v1/admin/fail/intel", headers=headers)
    for path in ("/health", "/api/v1/system"):
        payload = client.get(path).json()
        assert payload["mode"] == "fallback", path
        assert payload["toggles"] == ["intel"], path
        assert all(status == "unavailable" for status in payload["roles"].values()), path

    client.post("/api/v1/admin/restore", headers=headers)
    for path in ("/health", "/api/v1/system"):
        payload = client.get(path).json()
        assert payload["mode"] == "normal", path
        assert payload["toggles"] == [], path
        assert all(status == "ok" for status in payload["roles"].values()), path


def test_a_disabled_role_is_reported_consistently(client, monkeypatch, seeded_db):
    """A role-down toggle shows up in the mode, the roles and the toggles together."""
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    headers = {"X-Admin-Token": TOKEN}
    import app.engine as engine
    engine.recompute("boot", conn=seeded_db)

    client.post("/api/v1/admin/fail/role:hydraulic", headers=headers)
    payload = client.get("/api/v1/system").json()
    assert payload["toggles"] == ["role:hydraulic"]
    assert payload["roles"]["hydraulic"] == "unavailable"
    assert payload["roles"]["temporal"] == "ok"
    assert payload["mode"] == "normal", "one role down is not a fallback"


def test_reset_is_503_when_seed_is_not_deployed(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(runtime, "reset", lambda: False)
    assert client.post("/api/v1/admin/reset", headers={"X-Admin-Token": TOKEN}).status_code == 503


def test_read_only_blocks_writes_but_not_reads_or_admin(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    headers = {"X-Admin-Token": TOKEN}
    client.post("/api/v1/admin/fail/db_readonly", headers=headers)
    blocked = client.post("/api/v1/clock", json={"as_of": "2025-12-02T00:00:00Z"})
    assert blocked.status_code == 503 and blocked.json()["error"] == "read_only"
    assert client.get("/api/v1/clock").status_code == 200
    assert client.post("/api/v1/admin/restore", headers=headers).status_code == 200


def test_clock_moves_forward_only(client):
    assert client.get("/api/v1/clock").json()["as_of"] == "2025-12-01T18:00:00Z"
    forward = client.post("/api/v1/clock", json={"as_of": "2025-12-02T00:00:00Z"})
    assert forward.status_code == 200 and forward.json()["changed"] is True
    back = client.post("/api/v1/clock", json={"as_of": "2025-12-01T00:00:00Z"})
    assert back.status_code == 409
    assert client.get("/api/v1/clock").json()["as_of"] == "2025-12-02T00:00:00Z"
    naive = client.post("/api/v1/clock", json={"as_of": "2025-12-03T00:00:00"})
    assert naive.status_code == 422


def test_replay_unknown_and_not_deployed(client, monkeypatch):
    assert client.post("/api/v1/scenarios/z/replay").status_code == 404
    monkeypatch.setattr(runtime, "replay", lambda sid: None)
    assert client.post("/api/v1/scenarios/b/replay").status_code == 503


def test_replay_returns_the_engine_result(client, monkeypatch):
    monkeypatch.setattr(runtime, "replay", lambda sid: {"scenario": sid, "unchanged_only": False, "ok": True})
    body = client.post("/api/v1/scenarios/B/replay").json()
    assert body["scenario"] == "b" and body["unchanged_only"] is False


def test_replay_payload_accepts_contract_and_dataclass_results():
    """A's scenarios module returns a dataclass; the contract is a Pydantic model."""
    from dataclasses import dataclass, field
    from datetime import datetime, timezone

    from app.contracts import IngestResult, ReplayResult

    t0 = datetime(2025, 12, 1, 18, tzinfo=timezone.utc)
    t1 = datetime(2025, 12, 3, tzinfo=timezone.utc)
    contract = ReplayResult(scenario="b", as_of_before=t0, as_of_after=t0, unchanged_only=False, files=[
        IngestResult(file="b.csv", source="scenario_b", accepted=10, unchanged=0, rejected=0)])
    body = runtime._replay_payload(contract, t0, t0)
    assert body["accepted"] == 10 and body["files"] == ["b.csv"] and body["clock_advanced"] is False

    @dataclass
    class Legacy:
        scenario: str = "d"
        accepted: int = 0
        unchanged: int = 4
        rejected: int = 0
        files: list = field(default_factory=lambda: ["d.csv"])
        errors: list = field(default_factory=list)

        def as_dict(self):
            return dict(self.__dict__)

    body = runtime._replay_payload(Legacy(), t0, t1)
    assert body["unchanged_only"] is True and body["as_of_after"] == "2025-12-03T00:00:00Z"
    assert body["clock_advanced"] is True and body["ok"] is True


def test_cli_is_an_http_client(monkeypatch, capsys):
    """The CLI must talk to the server, never import ingest/engine in-process."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("x-admin-token")))
        return httpx.Response(200, json={"ok": True})

    real_client = httpx.Client
    monkeypatch.setattr(cli.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    assert cli.main(["replay", "b"]) == 0
    assert cli.main(["reset"]) == 0
    assert cli.main(["clock", "2025-12-02T00:00:00Z"]) == 0
    assert seen == [("POST", "/api/v1/scenarios/b/replay", None),
                    ("POST", "/api/v1/admin/reset", TOKEN),
                    ("POST", "/api/v1/clock", None)]
    source = open(cli.__file__, encoding="utf-8").read()
    assert "app.ingest" not in source.split('"""', 2)[2] and "app.engine" not in source


def test_cli_unreachable_server_is_a_clear_error(monkeypatch, capsys):
    monkeypatch.setenv("APP_URL", "http://127.0.0.1:9")
    assert cli.main(["health"]) == 3
    assert "cannot reach" in capsys.readouterr().err
