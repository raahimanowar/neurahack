"""Store validated records idempotently (ARCHITECTURE.md §5.3, §3.3, §8.2; TASKS.md A-08).

Duplicate policy (ARCH §5.3):

| Situation | Result |
|-----------|--------|
| same natural key, identical values | ``unchanged`` (counted, not a reject) |
| same key, same scenario source, different values (re-replay) | ``unchanged``, first apply wins (warning) |
| same key twice in one file, different values | later row rejected ``duplicate_key`` (identical repeat → ``unchanged``) |
| ``upload`` row whose ``(dma_id, ts)`` already exists from another source with different values | ``conflicting_duplicate`` |
| single-key entities (report, pressure event, work order, crew, site, landmark, DMA): same id, different values, any source | ``conflicting_duplicate``; the stored row is kept |

Special tables:
- ``sensor_feed``: last write wins, but only for a **newer** ``last_live_at`` (status-driven freshness, ARCH §3.3).
  Pressure events also create a ``sensor_feed`` row for their sensor if none exists yet (never overriding one).
- ``dma_geom``: fills ``dma.geom_json``.
- ``work_order_update``: merged into ``work_order`` by ``wo_id`` (``assignee_role`` untouched), then the linked case
  is synced through B-05's ``sync_work_order`` when that exists.
- ``metrics_eval`` (insert-or-ignore) and ``system_state`` (upsert) are bookkeeping, not counted as data rows.
- ``holdout`` rows are never stored in the production DB (eval only, A-24).
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from app.contracts import RejectRow

JSON_COLS = {"flags"}

# table → (natural key columns, columns compared for "identical"; None = all input columns)
KEYED: dict[str, tuple[tuple[str, ...], tuple[str, ...] | None]] = {
    "dma": (("dma_id",), ("name", "zone_code", "centroid_lat", "centroid_lon", "population_est",
                          "pipe_km_est", "parent_dma_id")),
    "dma_metric": (("dma_id", "ts", "source"), ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl", "flags")),
    "dma_status": (("dma_id", "ts", "source"), ("flags",)),
    "citizen_report": (("report_id",), ("ts", "channel", "text", "language_raw", "landmark", "dma_id_hint",
                                        "lat", "lon", "duplicate_of")),
    "pressure_event": (("event_id",), ("dma_id", "ts_start", "ts_end", "severity", "pressure_kpa", "sensor_id",
                                       "feed_status")),
    # Intake fields only: status/closed_at/resolution_code/notes change through work_order_update
    # files or the case UI (ARCH §5.3), so a re-uploaded CSV with an older status is not a conflict.
    "work_order": (("wo_id",), ("dma_id", "opened_at", "type", "priority_hint", "sla_hours_remaining",
                                "assignee_role")),
    "critical_site": (("site_id",), ("name", "site_type", "dma_id", "lat", "lon")),
    "crew": (("crew_id",), ("crew_name", "crew_type", "assignee_role", "shift", "shift_start", "shift_end",
                            "status", "base_zone_code", "max_jobs_per_shift")),
    "landmark": (("landmark_id",), ("landmark", "aliases", "dma_id", "lat", "lon")),
}
MULTI_SOURCE = {"dma_metric", "dma_status"}  # key includes `source`
# Write order inside one batch (a file only ever has one entity, but scenario JSON mixes tables).
ORDER = ["dma", "landmark", "critical_site", "crew", "work_order", "pressure_event", "sensor_feed",
         "dma_metric", "dma_status", "citizen_report", "dma_geom", "work_order_update",
         "metrics_eval", "system_state", "holdout"]
WO_UPDATE_FIELDS = ("status", "closed_at", "resolution_code", "notes")


@dataclass
class UpsertOutcome:
    accepted: int = 0
    unchanged: int = 0
    rejects: list[tuple[str, RejectRow, dict[str, Any]]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    by_table: dict[str, dict[str, int]] = field(default_factory=dict)

    def bump(self, table: str, what: str) -> None:
        t = self.by_table.setdefault(table, {"accepted": 0, "unchanged": 0})
        t[what] += 1
        if what == "accepted":
            self.accepted += 1
        else:
            self.unchanged += 1

    def reject(self, table: str, rec: dict, reason: str, message: str, fld: str | None = None) -> None:
        self.rejects.append((table, RejectRow(row_no=rec.get("_row", 1), field=fld, reason=reason,
                                              message=message), rec))


# ---------------------------------------------------------------- helpers
_COLS: dict[str, list[str]] = {}


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    if table not in _COLS:
        _COLS[table] = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    return _COLS[table]


def _db_value(col: str, v: Any) -> Any:
    return json.dumps(v, ensure_ascii=False) if col in JSON_COLS and v is not None else v


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def _row_equals(stored: sqlite3.Row, rec: dict, cols: tuple[str, ...]) -> bool:
    for c in cols:
        s = stored[c]
        if c in JSON_COLS and s is not None:
            s = json.loads(s)
        if not _same(s, rec.get(c)):
            return False
    return True


def _key_of(rec: dict, key: tuple[str, ...]) -> tuple:
    return tuple(rec.get(k) for k in key)


def _insert(conn: sqlite3.Connection, table: str, rec: dict, run_id: int | None) -> None:
    cols = [c for c in _columns(conn, table) if c in rec and c != "id"]
    vals = [_db_value(c, rec[c]) for c in cols]
    if "ingest_id" in _columns(conn, table) and run_id is not None:
        cols.append("ingest_id")
        vals.append(run_id)
    conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)


def _differs(rec: dict, prev: dict, cols: tuple[str, ...]) -> bool:
    return any(not _same(rec.get(c), prev.get(c)) for c in cols)


# ---------------------------------------------------------------- per-table upserts
def _upsert_keyed(conn, table, recs, source, run_id, out: UpsertOutcome) -> None:
    key, cmp_cols = KEYED[table]
    seen: dict[tuple, dict] = {}
    where = " AND ".join(f"{k} = ?" for k in key)
    for rec in recs:
        k = _key_of(rec, key)
        if k in seen:  # duplicate inside this file
            if _differs(rec, seen[k], cmp_cols):
                out.reject(table, rec, "duplicate_key",
                           f"{'/'.join(map(str, k))} appears more than once in this file with different values",
                           key[0])
            else:
                out.bump(table, "unchanged")
            continue
        seen[k] = rec
        stored = conn.execute(f"SELECT * FROM {table} WHERE {where}", k).fetchone()
        if stored is not None:
            if _row_equals(stored, rec, cmp_cols):
                out.bump(table, "unchanged")
                if table == "work_order" and not _row_equals(stored, rec, WO_UPDATE_FIELDS):
                    out.warnings.append(f"{rec['wo_id']}: CSV status '{rec.get('status')}' ignored; stored status "
                                        f"'{stored['status']}' is managed by work-order updates and cases")
            elif table in MULTI_SOURCE and source.startswith("scenario_"):
                out.bump(table, "unchanged")
                out.warnings.append(f"{table} {'/'.join(map(str, k))}: differs from the first apply of this "
                                    "scenario; first apply kept")
            else:
                out.reject(table, rec, "conflicting_duplicate",
                           f"{'/'.join(map(str, k))} already stored with different values; stored row kept", key[0])
            continue
        if table in MULTI_SOURCE and source == "upload":
            other = conn.execute(f"SELECT * FROM {table} WHERE dma_id = ? AND ts = ? AND source != ?",
                                 (rec["dma_id"], rec["ts"], source)).fetchall()
            if other:
                if all(_row_equals(o, rec, cmp_cols) for o in other):
                    out.bump(table, "unchanged")
                else:
                    srcs = ", ".join(sorted({o["source"] for o in other}))
                    out.reject(table, rec, "conflicting_duplicate",
                               f"{rec['dma_id']} at {rec['ts']} already stored from {srcs} with different values",
                               "ts")
                continue
        try:
            _insert(conn, table, rec, run_id)
            out.bump(table, "accepted")
        except sqlite3.IntegrityError as e:
            out.reject(table, rec, "integrity_error", f"database rejected the row: {e}")


def _upsert_sensor_feed(conn, recs, out: UpsertOutcome, *, derived: bool = False) -> None:
    for rec in recs:
        stored = conn.execute("SELECT * FROM sensor_feed WHERE sensor_id = ?", (rec["sensor_id"],)).fetchone()
        if stored is None:
            conn.execute("INSERT INTO sensor_feed(sensor_id, dma_id, feed_status, last_live_at, source)"
                         " VALUES (?,?,?,?,?)", (rec["sensor_id"], rec["dma_id"], rec["feed_status"],
                                                rec.get("last_live_at"), rec["source"]))
            if not derived:
                out.bump("sensor_feed", "accepted")
            continue
        if derived:
            continue  # a pressure event never overrides a known sensor status
        same = (stored["dma_id"], stored["feed_status"], stored["last_live_at"]) == \
               (rec["dma_id"], rec["feed_status"], rec.get("last_live_at"))
        older = rec.get("last_live_at") is None or (
            stored["last_live_at"] is not None and rec["last_live_at"] < stored["last_live_at"])
        if same:
            out.bump("sensor_feed", "unchanged")
        elif older:
            out.bump("sensor_feed", "unchanged")
            out.warnings.append(f"sensor {rec['sensor_id']}: status from {rec.get('last_live_at')} is older than "
                                f"the stored {stored['last_live_at']}; ignored")
        else:
            conn.execute("UPDATE sensor_feed SET dma_id=?, feed_status=?, last_live_at=?, source=? WHERE sensor_id=?",
                         (rec["dma_id"], rec["feed_status"], rec["last_live_at"], rec["source"], rec["sensor_id"]))
            out.bump("sensor_feed", "accepted")


def _sensors_from_pressure_events(recs, source: str) -> list[dict]:
    """ARCH §3.3: at seed, a sensor's status comes from its pressure events (later Scenario C overrides it)."""
    by_sensor: dict[str, dict] = {}
    for r in recs:
        if r.get("sensor_id"):
            by_sensor[r["sensor_id"]] = {"sensor_id": r["sensor_id"], "dma_id": r["dma_id"],
                                         "feed_status": r.get("feed_status") or "live", "last_live_at": None,
                                         "source": source}
    return list(by_sensor.values())


def _upsert_geom(conn, recs, out: UpsertOutcome) -> None:
    for rec in recs:
        stored = conn.execute("SELECT geom_json FROM dma WHERE dma_id = ?", (rec["dma_id"],)).fetchone()
        if stored is None:
            out.reject("dma_geom", rec, "unknown_dma", f"DMA '{rec['dma_id']}' is not in the master list", "dma_id")
        elif stored["geom_json"] is None:
            conn.execute("UPDATE dma SET geom_json = ? WHERE dma_id = ?", (rec["geom_json"], rec["dma_id"]))
            out.bump("dma_geom", "accepted")
        elif json.loads(stored["geom_json"]) == json.loads(rec["geom_json"]):
            out.bump("dma_geom", "unchanged")
        else:
            out.reject("dma_geom", rec, "conflicting_duplicate",
                       f"{rec['dma_id']} already has a different boundary; stored one kept", "geometry")


def _sync_case(conn, wo_id: str, update: dict, out: UpsertOutcome) -> None:
    try:
        from app.cases.wo_sync import sync_work_order  # B-05 (lives in wo_sync.py, not service.py)
    except ImportError:
        out.warnings.append(f"{wo_id}: case sync pending (B-05 sync_work_order not available yet)")
        return
    sync_work_order(conn, wo_id, update)


def _upsert_wo_update(conn, recs, out: UpsertOutcome) -> None:
    for rec in recs:
        stored = conn.execute("SELECT * FROM work_order WHERE wo_id = ?", (rec["wo_id"],)).fetchone()
        if stored is None:
            out.reject("work_order_update", rec, "unknown_work_order",
                       f"work order '{rec['wo_id']}' does not exist; nothing to update", "wo_id")
            continue
        changes = {f: rec[f] for f in WO_UPDATE_FIELDS if rec.get(f) is not None}
        if all(_same(stored[f], v) for f, v in changes.items()):
            out.bump("work_order_update", "unchanged")
            continue
        sets = ", ".join(f"{f} = ?" for f in changes)  # assignee_role is never touched (owner preserved)
        conn.execute(f"UPDATE work_order SET {sets} WHERE wo_id = ?", (*changes.values(), rec["wo_id"]))
        out.bump("work_order_update", "accepted")
        _sync_case(conn, rec["wo_id"], {**changes, "previous_status": stored["status"]}, out)


# ---------------------------------------------------------------- entry point
def upsert(conn: sqlite3.Connection, valid: dict[str, list[dict]], source: str, run_id: int | None) -> UpsertOutcome:
    """Write one file's valid records. The caller owns the transaction."""
    out = UpsertOutcome()
    for table in sorted(valid, key=lambda t: ORDER.index(t) if t in ORDER else len(ORDER)):
        recs = valid[table]
        if table in KEYED:
            _upsert_keyed(conn, table, recs, source, run_id, out)
            if table == "pressure_event":
                _upsert_sensor_feed(conn, _sensors_from_pressure_events(recs, source), out, derived=True)
        elif table == "sensor_feed":
            _upsert_sensor_feed(conn, recs, out)
        elif table == "dma_geom":
            _upsert_geom(conn, recs, out)
        elif table == "work_order_update":
            _upsert_wo_update(conn, recs, out)
        elif table == "metrics_eval":
            conn.executemany("INSERT OR IGNORE INTO metrics_eval(dma_id, ts, ground_truth_tag, source)"
                             " VALUES (?,?,?,?)", [(r["dma_id"], r["ts"], r["ground_truth_tag"], r["source"])
                                                   for r in recs])
        elif table == "system_state":
            for r in recs:
                conn.execute("INSERT INTO system_state(key, value) VALUES (?, ?) "
                             "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (r["key"], r["value"]))
        elif table == "holdout":
            out.warnings.append(f"{len(recs)} holdout row(s) not stored: holdout is applied only by eval/ (A-24)")
    return out
