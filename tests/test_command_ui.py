"""B-12 checks: Command page wires the queue, case card and role actions."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
SCRIPT = (ROOT / "web" / "js" / "command.js").read_text(encoding="utf-8")
STYLE = (ROOT / "web" / "css" / "app.css").read_text(encoding="utf-8")


def test_page_is_offline_and_uses_alpine():
    assert "http://" not in INDEX and "https://" not in INDEX
    assert "vendor/alpine.min.js" in INDEX
    assert "js/command.js" in INDEX
    assert "বেড়িবাঁধ" in INDEX
    assert 'x-data="commandApp()"' in INDEX


def test_status_strip_shows_as_of_roles_and_fallback_banner():
    for marker in ("as_of", "Roles ", "degraded", "fallback", "policy ", "CREW"):
        assert marker in INDEX
    assert "Fallback ranking · manual review" in INDEX


def test_queue_rows_show_factor_bars_and_confidence():
    for marker in ("factor-bar", "factorWidth(", "factorClass(", "review required",
                   "confidence ", "unranked", "Billing artifact · not ranked"):
        assert marker in INDEX


def test_case_card_shows_evidence_owner_status_and_alerts():
    for marker in ("Pattern", "Evidence", "Impact", "Next step", "Caveat", "Sent to",
                   "Owner", "Status", "Disagreements", "Alternatives considered",
                   "Human decides", "Suggested only. A human assigns.", "Export CSV"):
        assert marker in INDEX
    for marker in ("alert_en", "alert_bn", "alert_banglish", "বাংলা", "Banglish"):
        assert marker in INDEX or marker in SCRIPT


def test_role_actions_and_human_decisions_are_in_the_script():
    for marker in ('coordinator', 'crew_lead', 'nrw_analyst', 'ROLE_ACTIONS',
                   'NEXT', 'resolution_code', '/transition', '3000'):
        assert marker in SCRIPT
    assert "auto_dispatch" not in SCRIPT
    assert ".hatched" in STYLE


def test_command_page_is_served():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "Ranked queue" in response.text
    assert "Priority case" in response.text


def test_component_script_loads_before_alpine():
    """Alpine evaluates x-data on start, so commandApp must already exist."""
    for script in ("js/api.js", "js/shell.js", "js/map.js", "js/command.js"):
        assert INDEX.index(script) < INDEX.index("vendor/alpine.min.js"), script


def test_alpine_init_is_not_called_twice():
    """Alpine v3 calls init() itself; x-init="init()" would double the polling and the map."""
    assert 'x-init="init()"' not in INDEX


def test_factor_bars_use_each_rows_own_factors():
    assert "factorWidth(item, role)" in INDEX and "factorClass(item, role)" in INDEX
    assert '" na"' in SCRIPT and '" hatched"' in SCRIPT


def test_role_codes_follow_the_state_machine():
    from app.cases.states import ROLE_CODES

    for role, codes in ROLE_CODES.items():
        if role == "system":
            continue
        for code in codes:
            assert code in SCRIPT.split(role + ":", 1)[1].split("]", 1)[0], (role, code)


def test_patterns_map_to_safe_words_only():
    shell = (ROOT / "web" / "js" / "shell.js").read_text(encoding="utf-8")
    for word in ("Suspected loss", "Needs verification", "Billing artifact", "Demand surge"):
        assert word in shell
    lowered = (shell + SCRIPT + INDEX).lower()
    for banned in ("confirmed leak", "theft", "illegal", "fraud", "culprit"):
        assert banned not in lowered
