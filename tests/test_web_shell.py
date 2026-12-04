"""B-03 checks: offline vendored assets, CSS tokens and page shells."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "web" / "vendor"
PAGES = ("index.html", "ingest.html", "ops.html")

EXPECTED_ASSETS = (
    "alpine.min.js",
    "maplibre-gl.js",
    "maplibre-gl.css",
    "fonts/inter-latin-400-normal.woff2",
    "fonts/inter-latin-500-normal.woff2",
    "fonts/jetbrains-mono-latin-400-normal.woff2",
    "fonts/jetbrains-mono-latin-500-normal.woff2",
    "fonts/noto-sans-bengali-bengali-400-normal.woff2",
    "fonts/noto-sans-bengali-bengali-500-normal.woff2",
    "dhaka-basemap.geojson",
)


def test_vendor_assets_are_committed_files():
    missing = [name for name in EXPECTED_ASSETS if not (VENDOR / name).is_file()]
    assert not missing, f"missing vendored assets: {missing}"
    assert (VENDOR / "SOURCES.md").is_file()


def test_sources_checksums_match_the_files():
    rows = [
        line for line in (VENDOR / "SOURCES.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| `")
    ]
    assert len(rows) == len(EXPECTED_ASSETS)
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        name = cells[0].strip("`")
        recorded = cells[4]
        actual = hashlib.sha256((VENDOR / name).read_bytes()).hexdigest()
        assert actual == recorded, f"checksum mismatch for {name}"


def test_pages_reference_only_local_assets_and_render_bangla():
    for page in PAGES:
        text = (ROOT / "web" / page).read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text, f"CDN link in {page}"
        assert "vendor/alpine.min.js" in text
        assert "বেড়িবাঁধ" in text, f"Bangla test string missing in {page}"


def test_api_wrapper_uses_only_the_versioned_path():
    text = (ROOT / "web" / "js" / "api.js").read_text(encoding="utf-8")
    assert '"/api/v1"' in text
    assert "http://" not in text and "https://" not in text


def test_tokens_follow_design_palette():
    text = (ROOT / "web" / "css" / "tokens.css").read_text(encoding="utf-8")
    for token in ("--bg:", "--surface:", "--text:", "--accent:", "--loss:",
                  "--stale:", "--review:", "--artifact:", "--resolved:", "--radius:"):
        assert token in text
    assert "repeating-linear-gradient" in text
    assert "Noto Sans Bengali" in text


def test_shell_pages_are_served_offline(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import conn as db

    from app.main import app

    path = tmp_path / "clock.db"
    monkeypatch.setenv("DB_PATH", str(path))
    own = db.connect(path)
    try:
        db.init_db(own)
    finally:
        own.close()
    client = TestClient(app)
    for path in ("/", "/ingest.html", "/ops.html"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "বেড়িবাঁধ" in response.text
