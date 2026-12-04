"""B-08 checks: upload limits, reject counts and ingest listings."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

DMAS = ["DMA-GUL-014", "DMA-DHN-003", "DMA-MDP-007"]


def _seed_dmas(conn):
    for dma_id in DMAS:
        conn.execute(
            "INSERT OR IGNORE INTO dma(dma_id, name, zone_code, centroid_lat, centroid_lon) "
            "VALUES(?,?,?,?,?)", (dma_id, dma_id, dma_id[4:7], 23.75, 90.37),
        )
    conn.execute(
        "INSERT OR IGNORE INTO dma(dma_id, name, zone_code, centroid_lat, centroid_lon) "
        "VALUES('DMA-JTR-002','Jatrabari','JTR',23.71,90.44)"
    )


def test_invalid_ingest_upload_rejects_six_rows(tmp_db, data_dir):
    _seed_dmas(tmp_db)
    payload = (data_dir / "samples" / "invalid_ingest.csv").read_bytes()
    response = TestClient(app).post(
        "/api/v1/ingest/upload",
        files={"file": ("invalid_ingest.csv", payload, "text/csv")},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["entity"] == "dma_metrics"
    assert result["accepted"] == 0
    assert result["rejected"] == 6
    assert len(result["rejects"]) == 6

    runs = TestClient(app).get("/api/v1/ingest/runs").json()
    assert runs and runs[0]["source"] == "upload"
    rejects = TestClient(app).get(f"/api/v1/ingest/runs/{runs[0]['id']}/rejects").json()
    assert len(rejects) == 6
    assert {"invalid_timestamp", "unknown_dma", "unknown_flag", "not_numeric"} <= {
        row["reason"].split(":")[0] for row in rejects
    }


def test_upload_rejects_bad_extension_and_oversize(tmp_db):
    client = TestClient(app)
    bad = client.post("/api/v1/ingest/upload", files={"file": ("notes.txt", b"x", "text/plain")})
    assert bad.status_code == 415
    big = client.post(
        "/api/v1/ingest/upload",
        files={"file": ("big.csv", b"x" * (5 * 1024 * 1024 + 1), "text/csv")},
    )
    assert big.status_code == 413


def test_unknown_run_rejects_are_404(tmp_db):
    response = TestClient(app).get("/api/v1/ingest/runs/999/rejects")
    assert response.status_code == 404
