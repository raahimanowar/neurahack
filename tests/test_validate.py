"""A-07: validation + reject reasons (ARCHITECTURE.md §5.4; CONTEXT.md §12.6; TASKS.md A-07)."""

from __future__ import annotations

import logging

import pytest

from app.ingest import ingest_file
from app.ingest.validate import is_datetime, redact

# invalid_ingest.csv: data row → (reason code, field). CONTEXT.md §12.6.
EXPECTED_INVALID = {
    1: ("schema:metered_consumption_kl:minimum", "metered_consumption_kl"),  # -50
    2: ("invalid_timestamp", "ts"),                                          # "not-a-timestamp"
    3: ("unknown_dma", "dma_id"),                                            # DMA-XXX-999
    4: ("unknown_flag", "data_quality_flags"),                               # unknown_flag
    5: ("not_numeric", "metered_consumption_kl"),                            # "abc"
    6: ("missing_required:dma_id", "dma_id"),                                # empty dma_id
}


class _Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record):
        self.records.append(record)


def test_invalid_ingest_gives_six_coded_rejects(tmp_db, data_dir):
    sink = _Collect()  # B-02's JSON logger doesn't propagate, so attach a handler directly
    logging.getLogger("app.ingest").addHandler(sink)
    try:
        r = ingest_file(data_dir / "samples/invalid_ingest.csv", "upload", conn=tmp_db)
    finally:
        logging.getLogger("app.ingest").removeHandler(sink)
    assert (r.entity, r.accepted, r.rejected, r.error) == ("dma_metrics", 0, 6, None)
    got = {x.row_no: (x.reason, x.field) for x in r.rejects}
    for row, (reason, fld) in EXPECTED_INVALID.items():
        print(f"row {row}: {got[row][0]:40s} field={got[row][1]}")
    assert got == EXPECTED_INVALID
    # bookkeeping: ingest_reject rows + ingest_run counts
    rows = tmp_db.execute("SELECT row_no, reason FROM ingest_reject WHERE ingest_id=? ORDER BY row_no",
                          (r.run_id,)).fetchall()
    assert [(x["row_no"], x["reason"]) for x in rows] == [(k, v[0]) for k, v in EXPECTED_INVALID.items()]
    run = tmp_db.execute("SELECT accepted, rejected FROM ingest_run WHERE id=?", (r.run_id,)).fetchone()
    assert (run["accepted"], run["rejected"]) == (0, 6)
    # one WARN log line per reject
    warns = [rec for rec in sink.records if getattr(rec, "event", None) == "ingest.row_rejected"]
    assert len(warns) == 6 and all(w.levelname == "WARNING" for w in warns)
    assert all(any(reason in w.getMessage() for w in warns) for reason, _ in EXPECTED_INVALID.values())


@pytest.mark.parametrize("rel,source", [
    ("samples/dma_master.csv", "sample"), ("samples/dma_metrics.csv", "sample"),
    ("samples/citizen_reports.csv", "sample"), ("samples/work_orders.csv", "sample"),
    ("samples/pressure_events.csv", "sample"), ("samples/critical_sites.csv", "sample"),
    ("samples/crews.csv", "sample"), ("samples/landmark_gazetteer.csv", "sample"),
    ("samples/dma_boundaries.geojson", "sample"), ("samples/holdout_injection.csv", "holdout"),
    ("scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv", "scenario_a"),
    ("scenarios/scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b"),
    ("scenarios/scenario_b_report_flood/dma_metrics_overlay.csv", "scenario_b"),
    ("scenarios/scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c"),
    ("scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv", "scenario_d"),
    ("scenarios/scenario_e_case_closure/work_order_update.json", "scenario_e"),
    ("scenarios/scenario_e_case_closure/dma_metrics_normalize.csv", "scenario_e"),
])
def test_invalid_none_in_good_pack_files(master_db, data_dir, rel, source):
    if rel.endswith("work_order_update.json"):  # an update needs its work order (else unknown_work_order)
        ingest_file(data_dir / "samples/work_orders.csv", "sample", conn=master_db)
    r = ingest_file(data_dir / rel, source, conn=master_db)
    assert r.error is None and r.rejected == 0, [x.model_dump() for x in r.rejects]


def _csv(tmp_path, name, text):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return f


def test_invalid_schema_enum_and_report_fields(tmp_db, tmp_path):
    f = _csv(tmp_path, "r.csv",
             "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
             "R1,2025-12-01T17:00:00Z,tiktok,no water,en,Beribadh,,,,\n"
             "R2,2025-12-01T17:00:00Z,app,no water,en,Beribadh,,north,,\n"
             "R3,2025-12-01 17:00,app,no water,en,Beribadh,,,,\n"
             "R4,2025-12-01T17:00:00Z,app,,en,Beribadh,,,,\n")
    r = ingest_file(f, "upload", conn=tmp_db)
    got = {x.row_no: x.reason for x in r.rejects}
    assert got == {1: "schema:channel:enum", 2: "not_numeric", 3: "invalid_timestamp", 4: "missing_required:text"}


def test_invalid_pressure_and_work_order_rules(tmp_db, tmp_path):
    p = _csv(tmp_path, "p.csv", "event_id,dma_id,ts_start,ts_end,severity,pressure_kpa,sensor_id,feed_status\n"
                                "E1,DMA-GUL-014,2025-12-01T14:00:00Z,,extreme,140,S,live\n"
                                "E2,DMA-GUL-014,2025-12-01T14:00:00Z,,low,140,S,broken\n")
    assert {x.row_no: x.reason for x in ingest_file(p, "upload", conn=tmp_db).rejects} == {
        1: "schema:severity:enum", 2: "schema:feed_status:enum"}
    w = _csv(tmp_path, "w.csv", "wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
                                "W1,DMA-GUL-014,2025-11-18T08:00:00Z,theft_case,open,high,36,null\n")
    assert [x.reason for x in ingest_file(w, "upload", conn=tmp_db).rejects] == ["schema:type:enum"]


def test_invalid_metric_drops_its_ground_truth(master_db, tmp_path):
    f = _csv(tmp_path, "m.csv", "dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag\n"
                                "DMA-GUL-014,2025-12-02T00:00:00Z,-1,18,700,ok,physical_leak_onset\n"
                                "DMA-GUL-014,2025-12-03T00:00:00Z,700,18,735,ok,physical_leak_onset\n")
    r = ingest_file(f, "upload", conn=master_db)
    assert r.rejected == 1 and r.accepted == 1
    assert master_db.execute("SELECT ts FROM metrics_eval WHERE source='upload'").fetchall()[0][0] == "2025-12-03T00:00:00Z"


def test_invalid_scenario_c_with_bad_sensor(tmp_db, tmp_path):
    f = tmp_path / "c.json"
    f.write_text('{"global_ingest_status":"degraded","sensors":[{"sensor_id":"S1","dma_id":"DMA-GUL-014",'
                 '"feed_status":"asleep","last_live_at":"2025-12-01T14:32:00Z"},{"sensor_id":"S2"}],'
                 '"dma_metric_overlay":[{"dma_id":"DMA-XXX-999","ts":"2025-12-01T18:00:00Z","data_quality_flags":["stale"]}]}')
    got = sorted(x.reason for x in ingest_file(f, "scenario_c", conn=tmp_db).rejects)
    assert got == ["missing_required:dma_id", "schema:feed_status:enum", "unknown_dma"]


def test_invalid_helpers_timestamp_and_redaction():
    assert is_datetime("2025-12-01T18:00:00Z") and is_datetime("2025-12-01T18:00:00+06:00")
    assert not is_datetime("2025-12-01") and not is_datetime("2025-12-01T18:00:00") and not is_datetime(None)
    assert redact("call 01712345678 or +8801712-345678, mail a.b@x.com") == "call [redacted] or [redacted], mail [redacted]"
    assert redact("ts 2025-12-02T00:00:00Z WO-8831 DMA-GUL-014") == "ts 2025-12-02T00:00:00Z WO-8831 DMA-GUL-014"


def test_invalid_reject_raw_is_redacted(tmp_db, tmp_path):
    f = _csv(tmp_path, "r.csv", "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
                                "R9,bad-ts,app,call me 01712345678,en,Beribadh,,,,\n")
    r = ingest_file(f, "upload", conn=tmp_db)
    raw = tmp_db.execute("SELECT raw FROM ingest_reject WHERE ingest_id=?", (r.run_id,)).fetchone()["raw"]
    assert "01712345678" not in raw and "[redacted]" in raw
