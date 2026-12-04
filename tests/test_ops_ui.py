"""B-07 checks: the Ops page wires health, the failure toggles and the resulting states.

The admin API was already complete (B-10); this covers the page that drives it, so the
resilience demo can be run from the browser: disable a role → the role-down state, disable
the intelligence layer → the fallback state, then restore.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
OPS = (ROOT / "web" / "ops.html").read_text(encoding="utf-8")
SCRIPT = (ROOT / "web" / "js" / "ops.js").read_text(encoding="utf-8")


def test_ops_page_is_offline_and_uses_alpine():
    assert "http://" not in OPS and "https://" not in OPS
    assert "vendor/alpine.min.js" in OPS
    assert "js/ops.js" in OPS
    assert "js/api.js" in OPS
    assert 'x-data="opsApp()"' in OPS


def test_component_script_loads_before_alpine():
    """Alpine evaluates x-data on start, so opsApp must already exist."""
    assert OPS.index("js/ops.js") < OPS.index("vendor/alpine.min.js")


def test_health_cards_show_api_db_roles_feeds_crews_and_admin():
    for marker in ("API", "DB", "Roles", "Feeds", "Crews", "Admin"):
        assert marker in OPS
    for marker in ("rolesOk", "feedsDown", "crewsOnShift", "adminEnabled"):
        assert marker in SCRIPT


def test_the_failure_toggles_are_wired_to_the_admin_routes():
    for marker in ("/admin/fail/role:", "/admin/fail/intel", "/admin/fail/db_readonly",
                   "/admin/restore", "/admin/reset"):
        assert marker in SCRIPT, marker


def test_the_admin_token_is_entered_not_hardcoded():
    assert 'type="password"' in OPS
    assert "x-model=\"token\"" in OPS
    # the token must travel in the header, never in the URL
    assert "X-Admin-Token" in (ROOT / "web" / "js" / "api.js").read_text(encoding="utf-8")
    assert "testtoken" not in OPS and "testtoken" not in SCRIPT


def test_the_role_down_and_fallback_states_are_visible():
    """The page must show the role-down state and the fallback banner."""
    assert "disabled" in OPS and "unavailable" in OPS and "degraded" in OPS
    assert "fallback" in OPS
    assert "Fallback ranking · manual review" in OPS
    assert "isDown" in SCRIPT and "isIntelDown" in SCRIPT


def test_the_active_toggles_are_listed():
    assert "Active toggles" in OPS
    assert "x-for=\"target in toggles\"" in OPS


def test_feeds_and_crews_are_tabulated():
    for marker in ("Feeds", "Crews", "sensor_id", "crew_id", "on_shift", "last_live_at"):
        assert marker in OPS


def test_ops_page_is_served():
    response = TestClient(app).get("/ops.html")
    assert response.status_code == 200
    assert "Failure toggles" in response.text
    assert "Health" in response.text


def test_the_ops_script_is_served():
    response = TestClient(app).get("/js/ops.js")
    assert response.status_code == 200
    assert "opsApp" in response.text
