"""A-06: normalization of data-pack quirks (ARCHITECTURE.md §5.2; CONTEXT.md §12.5)."""

from __future__ import annotations

import json

import pytest

from app.ingest import ingest_file
from app.ingest.loaders import load_file
from app.ingest.normalize import clean, flags, normalize, num
from app.nlp.gazetteer import Gazetteer


@pytest.fixture(scope="module")
def gaz(data_dir):
    return Gazetteer.from_csv(data_dir / "samples/landmark_gazetteer.csv")


def norm(data_dir, rel, entity, source="sample", gaz=None):
    return normalize(entity, load_file(data_dir / rel), source, gazetteer=gaz)


# ------------------------------------------------------------------ helpers
def test_normalize_value_helpers():
    assert flags("stale|estimated") == ["stale", "estimated"]
    assert flags(" OK ") == ["ok"]
    assert flags(["stale", "estimated", "stale"]) == ["stale", "estimated"]
    assert flags("") is None and flags(None) is None
    assert flags("unknown_flag") == ["unknown_flag"]  # kept so A-07 can reject it
    for v in ("null", "NULL", " ", "", None, "None"):
        assert clean(v) is None
    assert num("707.0") == 707.0 and num("") is None
    assert num("abc") == "abc"  # kept raw for A-07's not_numeric reject


# ------------------------------------------------------------------ metrics + ground truth
def test_normalize_metrics_flags_and_ground_truth_split(data_dir):
    b = norm(data_dir, "samples/dma_metrics.csv", "dma_metrics")
    assert b.count("dma_metric") == 17
    assert all(isinstance(r["flags"], list) for r in b.records["dma_metric"])
    assert all("ground_truth_tag" not in r for r in b.records["dma_metric"])
    tags = {(r["dma_id"], r["ts"]): r["ground_truth_tag"] for r in b.records["metrics_eval"]}
    assert len(tags) == 5
    assert tags[("DMA-DHN-003", "2025-11-30T00:00:00Z")] == "billing_batch_artifact"
    billing = next(r for r in b.records["dma_metric"] if r["dma_id"] == "DMA-DHN-003" and r["ts"].startswith("2025-11-30"))
    assert billing["flags"] == ["billing_batch"] and billing["metered_consumption_kl"] == 520.8


def test_normalize_invalid_file_keeps_bad_values_for_validation(data_dir):
    b = norm(data_dir, "samples/invalid_ingest.csv", "dma_metrics", source="upload")
    recs = {r["_row"]: r for r in b.records["dma_metric"]}
    assert recs[1]["metered_consumption_kl"] == -50.0
    assert recs[2]["ts"] == "not-a-timestamp"
    assert recs[4]["flags"] == ["unknown_flag"]
    assert recs[5]["metered_consumption_kl"] == "abc"
    assert recs[6]["dma_id"] is None


# ------------------------------------------------------------------ Scenario C (flags only)
def test_normalize_scenario_c_never_creates_metric_rows(data_dir):
    b = norm(data_dir, "scenarios/scenario_c_stale_pressure/pressure_feed_status.json",
             "pressure_feed_status", source="scenario_c")
    assert b.count("dma_metric") == 0
    assert b.count("sensor_feed") == 3 and b.count("dma_status") == 2
    feeds = {r["dma_id"]: (r["feed_status"], r["last_live_at"]) for r in b.records["sensor_feed"]}
    assert feeds["DMA-GUL-014"] == ("stale", "2025-12-01T14:32:00Z")
    assert feeds["DMA-MDP-007"] == ("offline", "2025-12-01T10:05:00Z")
    assert feeds["DMA-DHN-003"][0] == "live"
    status = {r["dma_id"]: r["flags"] for r in b.records["dma_status"]}
    assert status == {"DMA-GUL-014": ["stale", "estimated"], "DMA-MDP-007": ["stale"]}
    assert b.records["system_state"] == [{"_row": 1, "key": "global_ingest_status", "value": "degraded"}]


# ------------------------------------------------------------------ work orders, reports, others
def test_normalize_work_orders_null_role(data_dir):
    b = norm(data_dir, "samples/work_orders.csv", "work_orders")
    roles = {r["wo_id"]: r["assignee_role"] for r in b.records["work_order"]}
    assert roles == {"WO-8831": "crew_lead_night", "WO-9012": "zone_engineer_mirpur", "WO-9100": None, "WO-9155": None}
    assert sum('assignee_role "null"' in w for w in b.warnings) == 2
    assert all(isinstance(r["sla_hours_remaining"], float) for r in b.records["work_order"])


def test_normalize_reports_language_and_dma(data_dir, gaz):
    b = norm(data_dir, "scenarios/scenario_b_report_flood/citizen_reports_burst.csv", "citizen_reports",
             source="scenario_b", gaz=gaz)
    recs = {r["report_id"]: r for r in b.records["citizen_report"]}
    assert len(recs) == 10
    assert all(r["dma_id"] == "DMA-DHN-003" and r["needs_review"] == 0 for r in recs.values())
    assert recs["RPT-B-0005"]["dma_source"] == "landmark" and recs["RPT-B-0005"]["lat"] is None
    assert recs["RPT-B-0002"]["duplicate_of"] == "RPT-B-0001" and recs["RPT-B-0004"]["duplicate_of"] is None
    s = norm(data_dir, "samples/citizen_reports.csv", "citizen_reports", gaz=gaz)
    langs = {r["report_id"]: (r["language_raw"], r["language_detected"]) for r in s.records["citizen_report"]}
    assert langs["RPT-1010"] == ("en", "bn_latn") and langs["RPT-1003"] == ("mixed", "bn")


def test_normalize_boundaries_and_wo_update(data_dir):
    g = norm(data_dir, "samples/dma_boundaries.geojson", "dma_boundaries")
    geo = {r["dma_id"]: json.loads(r["geom_json"])["type"] for r in g.records["dma_geom"]}
    assert geo == {"DMA-GUL-014": "Polygon", "DMA-MDP-007": "Polygon"}
    u = norm(data_dir, "scenarios/scenario_e_case_closure/work_order_update.json", "work_order_update", "scenario_e")
    assert u.records["work_order_update"][0] | {"_row": 1} == {
        "_row": 1, "wo_id": "WO-8831", "status": "closed", "closed_at": "2025-12-01T20:15:00Z",
        "resolution_code": "leak_repaired", "notes": "Acoustic survey confirmed joint leak; clamped.",
        "source": "scenario_e"}


def test_normalize_holdout_is_eval_only(data_dir):
    b = norm(data_dir, "samples/holdout_injection.csv", "holdout_injection", "holdout")
    assert set(b.records) == {"holdout"} and any("validation only" in w for w in b.warnings)


@pytest.mark.parametrize("rel", ["samples/dma_master.csv", "samples/crews.csv", "samples/critical_sites.csv",
                                 "samples/landmark_gazetteer.csv", "samples/pressure_events.csv"])
def test_normalize_reference_files_typed(data_dir, rel):
    from app.ingest.detect import detect_entity
    loaded = load_file(data_dir / rel)
    b = normalize(detect_entity(loaded), loaded, "sample")
    recs = next(iter(b.records.values()))
    assert len(recs) == len(loaded.rows)
    for r in recs:
        for k in ("centroid_lat", "lat", "pressure_kpa"):
            if k in r:
                assert isinstance(r[k], float), (rel, k, r[k])
        if "max_jobs_per_shift" in r:
            assert isinstance(r["max_jobs_per_shift"], int)
        if "ts_end" in r and r["event_id"] == "PE-4401":
            assert r["ts_end"] is None  # open event


def test_normalize_through_ingest_file(master_db, data_dir):
    r = ingest_file(data_dir / "scenarios/scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c", conn=master_db)
    summary = next(w for w in r.warnings if "valid row(s)" in w)
    assert "dma_status=2" in summary and "sensor_feed=3" in summary and "dma_metric" not in summary
    assert master_db.execute("SELECT COUNT(*) FROM dma_metric").fetchone()[0] == 0
    assert master_db.execute("SELECT COUNT(*) FROM dma_status").fetchone()[0] == 2
