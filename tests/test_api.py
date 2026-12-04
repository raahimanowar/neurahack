"""B-06 checks: read routes, headers and clean errors."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import app


DMAS = [
    ("DMA-GUL-014", "Mohammadpur Beribadh", "GUL", 23.7563, 90.3689),
    ("DMA-MDP-007", "Mirpur-10 Block A", "MDP", 23.8066, 90.3683),
    ("DMA-DHN-003", "Dhanmondi Rd 27 West", "DHN", 23.7461, 90.3824),
    ("DMA-JTR-002", "Jatrabari Kadamtali", "JTR", 23.7102, 90.4431),
]


def _seed(tmp_db) -> None:
    for dma_id, name, zone, lat, lon in DMAS:
        geom = None
        if dma_id in ("DMA-GUL-014", "DMA-MDP-007"):
            geom = json.dumps({"type": "Polygon", "coordinates": [[[lon - .002, lat - .002],
                                                                     [lon + .002, lat - .002],
                                                                     [lon + .002, lat + .002],
                                                                     [lon - .002, lat + .002],
                                                                     [lon - .002, lat - .002]]]})
        tmp_db.execute(
            "INSERT INTO dma(dma_id, name, zone_code, centroid_lat, centroid_lon, geom_json) "
            "VALUES(?,?,?,?,?,?)", (dma_id, name, zone, lat, lon, geom),
        )
    tmp_db.execute(
        "INSERT INTO sensor_feed(sensor_id, dma_id, feed_status, last_live_at, source) "
        "VALUES('SNS-GUL-14A','DMA-GUL-014','stale','2025-12-01T14:32:00Z','sample')"
    )
    tmp_db.execute(
        "INSERT INTO crew(crew_id, crew_name, crew_type, shift, shift_start, shift_end, "
        "status, max_jobs_per_shift) VALUES('CREW-N1','Night Acoustic','acoustic_survey',"
        "'night','2025-12-01T16:00:00Z','2025-12-02T02:00:00Z','available',2)"
    )


def _client(tmp_db, monkeypatch, fixture="fresh"):
    import app.fixtures as fixtures

    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", fixture)
    if fixture is None:  # no fixture: the runtime would fall back to a snapshot left by other tests
        from app import runtime

        engine = runtime.optional_module("app.engine")
        if engine is not None:
            engine.reset_memory()
    return TestClient(app)


def test_read_routes_carry_version_headers(tmp_db, monkeypatch):
    _seed(tmp_db)
    client = _client(tmp_db, monkeypatch)
    for path in ("/api/v1/queue", "/api/v1/dma/DMA-GUL-014", "/api/v1/map", "/api/v1/system"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["X-Policy-Version"] == "policy-1.0"
        assert response.headers["X-Snapshot-Version"] == "1"


def test_queue_is_served_from_the_snapshot(tmp_db, monkeypatch):
    _seed(tmp_db)
    payload = _client(tmp_db, monkeypatch).get("/api/v1/queue").json()
    assert [item["dma_id"] for item in payload["items"][:2]] == [
        "DMA-MDP-007", "DMA-GUL-014"
    ]
    assert "auto_dispatch" not in json.dumps(payload)


def test_dma_detail_and_unknown_dma(tmp_db, monkeypatch):
    _seed(tmp_db)
    client = _client(tmp_db, monkeypatch)
    detail = client.get("/api/v1/dma/DMA-GUL-014")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Mohammadpur Beribadh"
    assert detail.json()["assessment"]["dma_id"] == "DMA-GUL-014"
    missing = client.get("/api/v1/dma/DMA-XXX-999")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "unknown DMA"


def test_map_has_two_polygons_and_approx_points(tmp_db, monkeypatch):
    _seed(tmp_db)
    payload = _client(tmp_db, monkeypatch).get("/api/v1/map").json()
    features = payload["features"]
    assert sum(f["geometry"]["type"] == "Polygon" for f in features) == 2
    assert sum(f["properties"]["approx"] for f in features) == 2
    assert any(f["properties"]["rank_band"] == "high" for f in features)


def test_map_carries_sites_and_landmarks_for_orientation(tmp_db, monkeypatch):
    _seed(tmp_db)
    tmp_db.execute("INSERT INTO critical_site VALUES('SITE-001','Community Clinic','clinic',"
                   "'DMA-GUL-014',23.7551,90.3695)")
    tmp_db.execute("INSERT INTO landmark VALUES('LM-001','Beribadh','Beribadh|বেড়িবাঁধ',"
                   "'DMA-GUL-014',23.7563,90.3689)")
    payload = _client(tmp_db, monkeypatch).get("/api/v1/map").json()
    assert payload["type"] == "FeatureCollection"
    assert payload["context"]["sites"] == [{"id": "SITE-001", "name": "Community Clinic", "type": "clinic",
                                            "dma_id": "DMA-GUL-014", "lon": 90.3695, "lat": 23.7551}]
    assert [lm["name"] for lm in payload["context"]["landmarks"]] == ["Beribadh"]
    assert "aliases" not in payload["context"]["landmarks"][0]


def test_map_marks_degraded_dma_under_fixture_c(tmp_db, monkeypatch):
    _seed(tmp_db)
    payload = _client(tmp_db, monkeypatch, "c").get("/api/v1/map").json()
    gul = next(f for f in payload["features"] if f["properties"]["dma_id"] == "DMA-GUL-014")
    assert gul["properties"]["degraded"] is True


def test_system_status_fields(tmp_db, monkeypatch):
    _seed(tmp_db)
    payload = _client(tmp_db, monkeypatch).get("/api/v1/system").json()
    assert payload["seeded"] is True
    assert payload["mode"] == "normal"
    assert payload["feeds"][0]["feed_status"] == "stale"
    assert payload["crews"][0]["crew_id"] == "CREW-N1"
    assert payload["admin_token"] in ("ok", "insecure", "disabled")


def test_queue_without_snapshot_is_clean_503(tmp_db, monkeypatch):
    _seed(tmp_db)
    response = _client(tmp_db, monkeypatch, None).get("/api/v1/queue")
    assert response.status_code == 503
    assert response.json()["error"] == "snapshot_unavailable"


def test_version_headers_on_writes_errors_and_admin(tmp_db, monkeypatch):
    _seed(tmp_db)
    monkeypatch.setenv("ADMIN_TOKEN", "hdr-token")
    client = _client(tmp_db, monkeypatch)
    responses = [
        client.get("/api/v1/dma/DMA-NOPE-000"),                      # 404
        client.post("/api/v1/clock", json={"as_of": "2025-12-01T19:00:00Z"}),
        client.post("/api/v1/admin/restore", headers={"X-Admin-Token": "hdr-token"}),
        client.post("/api/v1/admin/restore"),                         # 401
    ]
    for response in responses:
        assert "X-Policy-Version" in response.headers, response.request.url
        assert "X-Snapshot-Version" in response.headers, response.request.url
    from app import state

    state.restore()
