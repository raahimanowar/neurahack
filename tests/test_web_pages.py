"""B-13 / B-14 / B-15 checks: ingest page, offline map, ops page, load-test summary route."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def _read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def test_pages_load_their_component_before_alpine():
    for page, script, component in (("ingest.html", "js/ingest.js", "ingestApp()"),
                                    ("ops.html", "js/ops.js", "opsApp()")):
        text = _read(page)
        assert f'x-data="{component}"' in text
        assert text.index("js/shell.js") < text.index(script) < text.index("vendor/alpine.min.js")
        assert 'x-init="init()"' not in text


def test_ingest_page_uses_upload_replay_and_runs():
    script = _read("js/ingest.js")
    for marker in ("/ingest/upload", "/scenarios/", "/ingest/runs", "unchanged", "5 * 1024 * 1024"):
        assert marker in script
    page = _read("ingest.html")
    for marker in ("detected: ", "reason code", "Warnings", "Ingest log", "Replay"):
        assert marker in page or marker in script
    assert "tr class=\"reject\"" in page


def test_map_is_offline_with_hatch_and_approx_markers():
    script = _read("js/map.js")
    assert "http://" not in script and "https://" not in script
    assert "addImage" in script and "fill-pattern" in script
    assert "approx" in script and "sources: {}" in script
    assert "/map" in script
    # orientation without tiles: grid, metric scale bar, critical sites and landmarks
    assert "ScaleControl" in script and '"grid"' in script
    assert "context.sites" in script and "context.landmarks" in script and "SITES_MIN_ZOOM" in script



def test_basemap_is_vendored_offline_and_credited():
    """The only geography is a committed OSM extract loaded from disk (no tiles, no network)."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "web" / "vendor" / "dhaka-basemap.geojson").read_text(encoding="utf-8"))
    kinds = {f["properties"]["kind"] for f in data["features"]}
    assert {"water", "waterway", "major", "minor", "rail"} <= kinds
    assert "OpenStreetMap" in data["attribution"]
    assert (root / "web" / "vendor" / "dhaka-basemap.geojson").stat().st_size < 1_000_000
    script = _read("js/map.js")
    assert '"vendor/dhaka-basemap.geojson"' in script
    assert "{z}" not in script and '"raster"' not in script  # no tile source of any kind
    assert "OpenStreetMap contributors" in _read("index.html")
    assert "dhaka-basemap.geojson" in (root / "web" / "vendor" / "SOURCES.md").read_text(encoding="utf-8")


def test_ops_page_toggles_go_through_admin_with_session_token():
    script = _read("js/ops.js") + _read("ops.html")
    for marker in ("/admin/", "sessionStorage", "role:", "intel", "db_readonly", "restore", "reset",
                   "/system/loadtest"):
        assert marker in script
    assert "localStorage" not in script  # token is kept for the tab only
    assert 'type="password"' in script


def test_loadtest_summary_404_then_served(tmp_path, monkeypatch, tmp_db):
    client = TestClient(app)
    path = tmp_path / "results.json"
    monkeypatch.setenv("LOADTEST_RESULTS", str(path))
    assert client.get("/api/v1/system/loadtest").status_code == 404
    path.write_text(json.dumps({"levels": [{"concurrency": 10, "p95_ms": 12.5}]}), encoding="utf-8")
    body = client.get("/api/v1/system/loadtest").json()
    assert body["levels"][0]["concurrency"] == 10
