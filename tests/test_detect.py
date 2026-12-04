"""A-04: loaders + entity detection + ingest_file skeleton (ARCHITECTURE.md §5.1)."""

from __future__ import annotations

import json

import pytest

from app.ingest import ingest_file
from app.ingest.detect import detect_entity, load_schemas
from app.ingest.loaders import LoadError, load_file

# Every file in the pack and the entity it must be detected as.
EXPECTED = {
    "samples/dma_master.csv": "dma_master",
    "samples/dma_metrics.csv": "dma_metrics",
    "samples/citizen_reports.csv": "citizen_reports",
    "samples/work_orders.csv": "work_orders",
    "samples/pressure_events.csv": "pressure_events",
    "samples/critical_sites.csv": "critical_sites",
    "samples/crews.csv": "crews",
    "samples/landmark_gazetteer.csv": "landmark_gazetteer",
    "samples/dma_boundaries.geojson": "dma_boundaries",
    "samples/invalid_ingest.csv": "dma_metrics",
    "samples/holdout_injection.csv": "holdout_injection",
    "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv": "dma_metrics",
    "scenarios/scenario_b_report_flood/citizen_reports_burst.csv": "citizen_reports",
    "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv": "dma_metrics",
    "scenarios/scenario_c_stale_pressure/pressure_feed_status.json": "pressure_feed_status",
    "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv": "dma_metrics",
    "scenarios/scenario_e_case_closure/work_order_update.json": "work_order_update",
    "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv": "dma_metrics",
}


def test_detect_covers_every_pack_file(data_dir):
    on_disk = {p.relative_to(data_dir).as_posix() for p in data_dir.rglob("*")
               if p.is_file() and p.suffix in (".csv", ".json", ".geojson") and "schemas" not in p.parts
               and not p.name.startswith(".") and "__MACOSX" not in p.parts}  # ignore macOS ._ / zip leftovers
    assert on_disk == set(EXPECTED), f"unexpected/missing files: {on_disk ^ set(EXPECTED)}"


@pytest.mark.parametrize("rel,entity", sorted(EXPECTED.items()))
def test_detect_entity_for_pack_file(data_dir, rel, entity):
    loaded = load_file(data_dir / rel)
    got = detect_entity(loaded, load_schemas(str(data_dir / "schemas")))
    print(f"{rel:65s} -> {got}  ({len(loaded.rows)} rows)")
    assert got == entity


def test_detect_geojson_rows(data_dir):
    loaded = load_file(data_dir / "samples/dma_boundaries.geojson")
    assert [r["dma_id"] for r in loaded.rows] == ["DMA-GUL-014", "DMA-MDP-007"]
    assert loaded.rows[0]["geometry"]["type"] == "Polygon"


def test_detect_scenario_c_keeps_structure(data_dir):
    loaded = load_file(data_dir / "scenarios/scenario_c_stale_pressure/pressure_feed_status.json")
    assert loaded.kind == "json_object"
    assert len(loaded.raw["sensors"]) == 3 and len(loaded.raw["dma_metric_overlay"]) == 2


def test_detect_reorders_and_bom_do_not_matter(tmp_path, data_dir):
    f = tmp_path / "x.csv"
    f.write_text("﻿ts,night_flow_kl_h,dma_id,metered_consumption_kl,data_quality_flags\n"
                 "2025-12-02T00:00:00Z,18.9,DMA-GUL-014,707,ok\n", encoding="utf-8")
    assert detect_entity(load_file(f), load_schemas(str(data_dir / "schemas"))) == "dma_metrics"


# ------------------------------------------------------------------ negative cases
@pytest.mark.parametrize("name,content,expect", [
    ("unknown.csv", "a,b,c\n1,2,3\n", "not recognized"),
    ("partial.csv", "dma_id,ts,night_flow_kl_h\nDMA-GUL-014,2025-12-02T00:00:00Z,18\n", "missing"),
    ("empty.csv", "", "empty file"),
    ("bad.json", "{not json", "invalid JSON"),
    ("scalar.json", "42", "object or a list"),
    ("notes.txt", "hello", "unsupported file type"),
])
def test_detect_bad_files_give_error_not_crash(tmp_path, name, content, expect):
    f = tmp_path / name
    f.write_text(content, encoding="utf-8")
    r = ingest_file(f, "upload")
    assert r.entity is None and r.error and expect in r.error, r
    assert r.accepted == 0 and r.run_id is not None


def test_detect_binary_file_is_rejected(tmp_path):
    f = tmp_path / "blob.csv"
    f.write_bytes(b"\xff\xfe\x00\x81garbage")
    r = ingest_file(f, "upload")
    assert r.error and "UTF-8" in r.error


def test_ingest_file_records_run_and_reports_honestly(tmp_db, data_dir):
    r = ingest_file(data_dir / "samples/invalid_ingest.csv", "upload", conn=tmp_db)
    assert (r.entity, r.accepted, r.rejected, r.error) == ("dma_metrics", 0, 6, None)
    assert any(w.startswith("stored: nothing") for w in r.warnings)  # every row was rejected
    row = tmp_db.execute("SELECT entity, source, warnings FROM ingest_run WHERE id=?", (r.run_id,)).fetchone()
    assert (row["entity"], row["source"]) == ("dma_metrics", "upload")
    assert json.loads(row["warnings"]) == r.warnings


def test_ingest_file_rejects_unknown_source(tmp_path):
    with pytest.raises(ValueError):
        ingest_file(tmp_path / "x.csv", "random")


def test_ingest_file_display_name_for_uploads(tmp_db, data_dir, tmp_path):
    """Uploads are saved to a temp file; the original name must reach ingest_run, rejects and logs."""
    import shutil

    tmp = tmp_path / "tmpk3j9x.csv"
    shutil.copy(data_dir / "samples/invalid_ingest.csv", tmp)
    r = ingest_file(tmp, "upload", conn=tmp_db, display_name="invalid_ingest.csv")
    assert r.file == "invalid_ingest.csv" and r.rejected == 6
    assert tmp_db.execute("SELECT file FROM ingest_run WHERE id=?", (r.run_id,)).fetchone()[0] == "invalid_ingest.csv"
    r2 = ingest_file(tmp, "upload", conn=tmp_db, display_name="../../etc/evil.csv")  # path parts dropped
    assert r2.file == "evil.csv"
