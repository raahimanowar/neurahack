"""A-08: idempotent upsert + duplicate policy (ARCHITECTURE.md §5.3, §3.3, §8.2; TASKS.md A-08)."""

from __future__ import annotations

import json

import pytest

import app.ingest as ingest_mod
from app.ingest import ingest_file

# Seed order (masters first), then scenarios A–E.
PACK = [
    ("samples/landmark_gazetteer.csv", "sample"), ("samples/critical_sites.csv", "sample"),
    ("samples/crews.csv", "sample"), ("samples/work_orders.csv", "sample"),
    ("samples/pressure_events.csv", "sample"), ("samples/dma_metrics.csv", "sample"),
    ("samples/citizen_reports.csv", "sample"), ("samples/dma_boundaries.geojson", "sample"),
    ("scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv", "scenario_a"),
    ("scenarios/scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b"),
    ("scenarios/scenario_b_report_flood/dma_metrics_overlay.csv", "scenario_b"),
    ("scenarios/scenario_c_stale_pressure/pressure_feed_status.json", "scenario_c"),
    ("scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv", "scenario_d"),
    ("scenarios/scenario_e_case_closure/work_order_update.json", "scenario_e"),
    ("scenarios/scenario_e_case_closure/dma_metrics_normalize.csv", "scenario_e"),
]
EXPECTED_ROWS = {"dma": 8, "dma_metric": 17 + 1 + 1 + 2 + 1, "dma_status": 2, "citizen_report": 15,
                 "work_order": 4, "pressure_event": 3, "sensor_feed": 3, "critical_site": 5, "crew": 5,
                 "landmark": 8, "metrics_eval": 5 + 1 + 2}


def _count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _csv(tmp_path, name, text):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return f


METRIC_HDR = "dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"


@pytest.fixture()
def loaded_db(master_db, data_dir):
    first = {}
    for rel, src in PACK:
        r = ingest_file(data_dir / rel, src, conn=master_db)
        assert r.error is None and r.rejected == 0, (rel, r)
        first[rel] = r
    return master_db, first


# ------------------------------------------------------------------ idempotency
def test_upsert_whole_pack_then_again_is_all_unchanged(loaded_db, data_dir):
    db, first = loaded_db
    for table, n in EXPECTED_ROWS.items():
        assert _count(db, table) == n, table
    assert _count(db, "dma") == 8 and db.execute("SELECT COUNT(*) FROM dma WHERE geom_json IS NOT NULL").fetchone()[0] == 2
    for rel, src in [("samples/dma_master.csv", "sample"), *PACK]:
        again = ingest_file(data_dir / rel, src, conn=db)
        print(f"{rel:62s} 2nd run: accepted={again.accepted} unchanged={again.unchanged} rejected={again.rejected}")
        assert (again.accepted, again.rejected, again.error) == (0, 0, None), (rel, again)
        assert again.unchanged >= 1
    for table, n in EXPECTED_ROWS.items():  # nothing new appeared
        assert _count(db, table) == n, table


def test_upsert_counts_on_first_run(loaded_db):
    _, first = loaded_db
    assert first["samples/dma_metrics.csv"].accepted == 17
    assert first["scenarios/scenario_b_report_flood/citizen_reports_burst.csv"].accepted == 10
    c = first["scenarios/scenario_c_stale_pressure/pressure_feed_status.json"]
    assert c.accepted == 5  # 2 dma_status + 3 sensor updates (stale, offline, live with last_live_at)


# ------------------------------------------------------------------ duplicate policy
def test_upsert_duplicate_key_inside_one_file(master_db, tmp_path):
    f = _csv(tmp_path, "m.csv", METRIC_HDR +
             "DMA-GUL-014,2025-12-05T00:00:00Z,700,18,735,ok\n"
             "DMA-GUL-014,2025-12-05T00:00:00Z,700,18,735,ok\n"      # identical repeat → unchanged
             "DMA-GUL-014,2025-12-05T00:00:00Z,999,18,735,ok\n")     # same key, other values → duplicate_key
    r = ingest_file(f, "upload", conn=master_db)
    assert (r.accepted, r.unchanged, [x.reason for x in r.rejects]) == (1, 1, ["duplicate_key"])
    assert r.rejects[0].row_no == 3


def test_upsert_upload_conflicting_with_sample(loaded_db, tmp_path):
    db, _ = loaded_db
    same = _csv(tmp_path, "same.csv", METRIC_HDR + "DMA-GUL-014,2025-11-28T00:00:00Z,700.0,18.2,735.0,ok\n")
    assert (ingest_file(same, "upload", conn=db).unchanged, _count(db, "dma_metric")) == (1, EXPECTED_ROWS["dma_metric"])
    diff = _csv(tmp_path, "diff.csv", METRIC_HDR + "DMA-GUL-014,2025-11-28T00:00:00Z,999,18.2,735,ok\n")
    r = ingest_file(diff, "upload", conn=db)
    assert [x.reason for x in r.rejects] == ["conflicting_duplicate"] and "sample" in r.rejects[0].message
    assert db.execute("SELECT metered_consumption_kl FROM dma_metric WHERE dma_id='DMA-GUL-014' "
                      "AND ts='2025-11-28T00:00:00Z'").fetchone()[0] == 700.0


def test_upsert_single_key_conflicts_keep_stored_row(loaded_db, tmp_path):
    db, _ = loaded_db
    rep = _csv(tmp_path, "r.csv", "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
                                  "RPT-1001,2025-12-01T16:05:00Z,social,edited text,bn,Beribadh,DMA-GUL-014,,,\n")
    assert [x.reason for x in ingest_file(rep, "upload", conn=db).rejects] == ["conflicting_duplicate"]
    wo = _csv(tmp_path, "w.csv", "wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
                                 "WO-9012,DMA-MDP-007,2025-11-25T10:00:00Z,pressure_survey,closed,medium,72,zone_engineer_mirpur\n")
    r = ingest_file(wo, "upload", conn=db)  # status differs only: managed by updates/cases → ignored
    assert (r.unchanged, r.rejected) == (1, 0) and any("status 'closed' ignored" in w for w in r.warnings)
    assert db.execute("SELECT status FROM work_order WHERE wo_id='WO-9012'").fetchone()[0] == "assigned"
    wo2 = _csv(tmp_path, "w2.csv", "wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
                                   "WO-9012,DMA-GUL-014,2025-11-25T10:00:00Z,pressure_survey,assigned,medium,72,zone_engineer_mirpur\n")
    assert [x.reason for x in ingest_file(wo2, "upload", conn=db).rejects] == ["conflicting_duplicate"]  # intake field


def test_upsert_scenario_replay_first_apply_wins(loaded_db, tmp_path):
    db, _ = loaded_db
    f = _csv(tmp_path, "a.csv", METRIC_HDR + "DMA-JTR-002,2025-12-02T00:00:00Z,1.0,1.0,1.0,ok\n")
    r = ingest_file(f, "scenario_a", conn=db)
    assert (r.accepted, r.unchanged, r.rejected) == (0, 1, 0)
    assert any("first apply kept" in w for w in r.warnings)
    assert db.execute("SELECT metered_consumption_kl FROM dma_metric WHERE source='scenario_a'").fetchone()[0] == 612.0


# ------------------------------------------------------------------ sensors (status-driven freshness)
def test_upsert_sensor_status_rules(loaded_db, data_dir, tmp_path):
    db, _ = loaded_db
    feeds = {r["sensor_id"]: (r["feed_status"], r["last_live_at"]) for r in db.execute("SELECT * FROM sensor_feed")}
    assert feeds == {"SNS-GUL-14A": ("stale", "2025-12-01T14:32:00Z"),
                     "SNS-MDP-07B": ("offline", "2025-12-01T10:05:00Z"),
                     "SNS-DHN-03": ("live", "2025-12-01T18:00:00Z")}
    # re-ingesting pressure events never overrides the Scenario C status
    ingest_file(data_dir / "samples/pressure_events.csv", "sample", conn=db)
    assert db.execute("SELECT feed_status FROM sensor_feed WHERE sensor_id='SNS-GUL-14A'").fetchone()[0] == "stale"
    # an older status is ignored; a newer one wins
    def c_file(name, status, live):
        f = tmp_path / name
        f.write_text(json.dumps({"global_ingest_status": "ok", "sensors": [
            {"sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": status, "last_live_at": live}],
            "dma_metric_overlay": []}))
        return f
    old = ingest_file(c_file("old.json", "live", "2025-12-01T12:00:00Z"), "upload", conn=db)
    assert old.accepted == 0 and any("older" in w for w in old.warnings)
    new = ingest_file(c_file("new.json", "live", "2025-12-01T19:00:00Z"), "upload", conn=db)
    assert new.accepted == 1
    assert db.execute("SELECT feed_status FROM sensor_feed WHERE sensor_id='SNS-GUL-14A'").fetchone()[0] == "live"


# ------------------------------------------------------------------ work-order merge (Scenario E)
def test_upsert_wo_update_merges_and_keeps_owner(loaded_db, tmp_path):
    db, first = loaded_db
    wo = db.execute("SELECT * FROM work_order WHERE wo_id='WO-8831'").fetchone()
    assert (wo["status"], wo["closed_at"], wo["resolution_code"], wo["assignee_role"]) == \
        ("closed", "2025-12-01T20:15:00Z", "leak_repaired", "crew_lead_night")
    # B-05's sync_work_order is present now: no "pending" warning (no case was seeded in this DB, so no audit row)
    assert not any("case sync pending" in w for w in first["scenarios/scenario_e_case_closure/work_order_update.json"].warnings)
    f = tmp_path / "u.json"
    f.write_text(json.dumps({"wo_id": "WO-0000", "status": "closed"}))
    assert [x.reason for x in ingest_file(f, "upload", conn=db).rejects] == ["unknown_work_order"]


# ------------------------------------------------------------------ safety
def test_upsert_needs_master_list(tmp_db, data_dir):
    r = ingest_file(data_dir / "samples/dma_metrics.csv", "sample", conn=tmp_db)
    assert r.accepted == 0 and "dma_master" in (r.error or "")
    assert _count(tmp_db, "dma_metric") == 0


def test_upsert_failure_rolls_back_the_whole_file(master_db, data_dir, monkeypatch):
    real = ingest_mod.upsert

    def boom(conn, valid, source, run_id):
        real(conn, valid, source, run_id)  # writes rows...
        raise RuntimeError("disk full")    # ...then fails

    monkeypatch.setattr(ingest_mod, "upsert", boom)
    r = ingest_file(data_dir / "samples/dma_metrics.csv", "sample", conn=master_db)
    assert r.error and "nothing stored" in r.error and r.accepted == 0
    assert _count(master_db, "dma_metric") == 0 and _count(master_db, "metrics_eval") == 0
    assert master_db.execute("SELECT error FROM ingest_run WHERE id=?", (r.run_id,)).fetchone()[0] == r.error


def test_upsert_holdout_never_stored(master_db, data_dir):
    r = ingest_file(data_dir / "samples/holdout_injection.csv", "holdout", conn=master_db)
    assert r.accepted == 0 and any("holdout" in w for w in r.warnings)
    assert _count(master_db, "dma_metric") == 0


# ------------------------------------------------------------------ A ↔ B-05 seam (Scenario E, ARCH §8.2)
def test_upsert_scenario_e_closes_seeded_case_via_b05(master_db, data_dir):
    from datetime import datetime

    import app.engine as engine
    from app.cases.service import seed_cases

    db = master_db
    for f in ("work_orders.csv", "dma_metrics.csv"):
        ingest_file(data_dir / "samples" / f, "sample", conn=db)
    assert seed_cases(db) == 4                                       # B-05: CASE-<wo_id> for open WOs
    case = db.execute("SELECT state, owner FROM cases WHERE case_id='CASE-WO-8831'").fetchone()
    assert (case["state"], case["owner"]) == ("new", "crew_lead_night")
    upd = data_dir / "scenarios/scenario_e_case_closure/work_order_update.json"
    r = ingest_file(upd, "scenario_e", conn=db)
    assert r.accepted == 1 and not any("pending" in w for w in r.warnings)
    case = db.execute("SELECT state, owner FROM cases WHERE case_id='CASE-WO-8831'").fetchone()
    assert (case["state"], case["owner"]) == ("closed", "crew_lead_night")   # owner preserved
    audit = db.execute("SELECT actor, actor_role, from_state, to_state, resolution_code FROM case_audit "
                       "WHERE case_id='CASE-WO-8831' ORDER BY id").fetchall()
    assert tuple(audit[-1]) == ("system:wo_sync", "system", "new", "closed", "leak_repaired")
    n = len(audit)
    assert ingest_file(upd, "scenario_e", conn=db).unchanged == 1                       # re-replay …
    assert db.execute("SELECT COUNT(*) FROM case_audit WHERE case_id='CASE-WO-8831'").fetchone()[0] == n  # … no new audit
    # the rest of Scenario E: metrics normalize, so no new auto-case opens for GUL-014
    ingest_file(data_dir / "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv", "scenario_e", conn=db)
    engine.reset_memory()
    engine.recompute("t", conn=db, as_of=datetime.fromisoformat("2025-12-02T00:00:00+00:00"), disabled=set(), roles={})
    assert engine.dma_detail("DMA-GUL-014").case.state == "closed"           # B-05 case_summary in A-12 detail
    assert not db.execute("SELECT 1 FROM cases WHERE case_id LIKE 'CASE-DMA-GUL-014-%'").fetchone()
    engine.reset_memory()


def test_engine_fixture_dev_switch(monkeypatch):
    import app.engine as engine
    import app.fixtures as fixtures

    engine.reset_memory()
    assert engine.current() is None
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", "c")
    snap = engine.current()
    assert snap is not None and snap.items and engine.dma_detail("DMA-GUL-014") is None  # fixture: queue only
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", None)
    assert engine.current() is None
