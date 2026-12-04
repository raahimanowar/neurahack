"""A-01: DB schema + connection (ARCHITECTURE.md §8, §9; TASKS.md A-01)."""

from __future__ import annotations

import sqlite3

import pytest

from app.db.conn import connect, init_db, session, table_names

ARCH_9_TABLES = {
    "system_state", "dma", "dma_metric", "dma_status", "sensor_feed", "pressure_event",
    "citizen_report", "work_order", "critical_site", "crew", "landmark", "ingest_run",
    "ingest_reject", "metrics_eval", "queue_snapshot", "cases", "case_audit", "fusion_event",
}

DMA = ("DMA-GUL-014", "Mohammadpur Beribadh", "GUL", 23.7563, 90.3689, 42000, 18.2)


@pytest.fixture()
def db(tmp_db):
    """Shared tmp_db (conftest) plus one DMA row for FK tests."""
    tmp_db.execute(
        "INSERT INTO dma(dma_id,name,zone_code,centroid_lat,centroid_lon,population_est,pipe_km_est) "
        "VALUES (?,?,?,?,?,?,?)", DMA)
    return tmp_db


def test_schema_all_tables_exist(db):
    missing = ARCH_9_TABLES - table_names(db)
    assert not missing, f"missing tables: {missing}"


def test_schema_applies_twice(tmp_path):
    conn = connect(tmp_path / "twice.db")
    init_db(conn)
    init_db(conn)  # must not raise
    assert conn.execute("SELECT value FROM system_state WHERE key='schema_version'").fetchone()[0] == "1"


def test_schema_pragmas(db):
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 3000


def test_schema_foreign_key_rejects_unknown_dma(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO dma_metric(dma_id,ts,metered_consumption_kl,night_flow_kl_h,source) "
                   "VALUES ('DMA-XXX-999','2025-12-02T00:00:00Z',707,18.9,'upload')")


def test_schema_metric_constraints(db):
    row = "INSERT INTO dma_metric(dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,source) VALUES (?,?,?,?,?,?)"
    db.execute(row, ("DMA-GUL-014", "2025-11-28T00:00:00Z", 700, 18.2, 735, "sample"))
    db.execute(row, ("DMA-GUL-014", "2025-11-28T00:00:00Z", 700, 18.2, 735, "generated"))  # other source ok
    with pytest.raises(sqlite3.IntegrityError):  # UNIQUE(dma_id, ts, source)
        db.execute(row, ("DMA-GUL-014", "2025-11-28T00:00:00Z", 701, 18.2, 735, "sample"))
    with pytest.raises(sqlite3.IntegrityError):  # negative consumption
        db.execute(row, ("DMA-GUL-014", "2025-11-29T00:00:00Z", -50, 18.9, 745, "upload"))


def test_schema_case_checks_and_one_open_case_per_dma(db):
    ins = "INSERT INTO cases(case_id,dma_id,state,owner,opened_at,updated_at) VALUES (?,?,?,?,?,?)"
    t = "2025-12-01T18:00:00Z"
    db.execute(ins, ("CASE-A", "DMA-GUL-014", "new", "control_room", t, t))
    with pytest.raises(sqlite3.IntegrityError):  # second open case for the same DMA
        db.execute(ins, ("CASE-B", "DMA-GUL-014", "assigned", "control_room", t, t))
    db.execute("UPDATE cases SET state='closed' WHERE case_id='CASE-A'")
    db.execute(ins, ("CASE-B", "DMA-GUL-014", "new", "control_room", t, t))  # allowed once A is closed
    with pytest.raises(sqlite3.IntegrityError):  # unknown state
        db.execute(ins, ("CASE-C", "DMA-GUL-014", "done", "control_room", t, t))


def test_schema_audit_role_and_resolution_checks(db):
    t = "2025-12-01T18:00:00Z"
    db.execute("INSERT INTO cases(case_id,dma_id,state,owner,opened_at,updated_at) "
               "VALUES ('CASE-A','DMA-GUL-014','new','control_room',?,?)", (t, t))
    ok = ("INSERT INTO case_audit(case_id,ts,actor,actor_role,from_state,to_state,resolution_code) "
          "VALUES ('CASE-A',?,?,?,?,?,?)")
    db.execute(ok, (t, "system:wo_sync", "system", "in_progress", "closed", "leak_repaired"))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ok, (t, "x", "admin", "new", "assigned", None))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ok, (t, "x", "coordinator", "new", "closed", "theft_confirmed"))


def test_schema_session_commits_and_rolls_back(tmp_path):
    path = tmp_path / "s.db"
    with session(path) as conn:
        init_db(conn)
        conn.execute("INSERT INTO system_state VALUES ('as_of','2025-12-01T18:00:00Z')")
    with pytest.raises(RuntimeError):
        with session(path) as conn:
            conn.execute("UPDATE system_state SET value='X' WHERE key='as_of'")
            raise RuntimeError("boom")
    conn = connect(path)
    assert conn.execute("SELECT value FROM system_state WHERE key='as_of'").fetchone()[0] == "2025-12-01T18:00:00Z"


def test_harness_isolates_db_path(tmp_db, tmp_path):
    """A-03: every test gets its own DB file via DB_PATH; nothing touches /var/lib."""
    import os

    from app.db.conn import db_path

    assert db_path() == str(tmp_path / "neurahack.db")
    assert os.environ["AS_OF"] == "2025-12-01T18:00:00Z"


def test_harness_seeded_db_and_client_skip_until_built(request):
    """A-03: seeded_db (A-10) and client (B-02) skip cleanly instead of erroring."""
    for name in ("seeded_db", "client"):
        try:
            request.getfixturevalue(name)
        except pytest.skip.Exception as e:
            assert "not available yet" in str(e)


def test_harness_isolates_b02_clock(tmp_path):
    """A-03 + B-02: the simulated clock writes into this test's DB, never a shared or system path."""
    import app.clock as clock
    from datetime import datetime

    assert clock._DB_PATH == tmp_path / "neurahack.db"
    assert clock.advance_to(datetime.fromisoformat("2025-12-02T00:00:00+00:00"))
    from app.db.conn import connect
    assert connect(tmp_path / "neurahack.db").execute(
        "SELECT value FROM system_state WHERE key='as_of'").fetchone()[0] == "2025-12-02T00:00:00Z"


def test_ingest_logs_are_json_lines_on_stdout(tmp_db, data_dir, capsys):
    """B-02 alignment: ingest events reach the JSON log stream with details in the redacted message."""
    import json
    import logging
    import sys

    from app.ingest import ingest_file
    handler = logging.getLogger("app.ingest").handlers[0]
    handler.setStream(sys.stdout)  # bind to pytest's captured stdout for this test
    ingest_file(data_dir / "samples/invalid_ingest.csv", "upload", conn=tmp_db)
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    rejected = [x for x in lines if x["event"] == "ingest.row_rejected"]
    done = [x for x in lines if x["event"] == "ingest.completed"]
    assert len(rejected) == 6 and rejected[0]["level"] == "WARNING" and "unknown_dma" in " ".join(x["message"] for x in rejected)
    assert len(done) == 1 and "rejected 6" in done[0]["message"]
