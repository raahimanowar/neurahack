"""Ingest entry point (ARCHITECTURE.md §5; PLAN.md §3.1).

Every path into the system (upload, scenario replay, CLI via HTTP, boot seed)
calls :func:`ingest_file`. Pipeline:

    load (A-04) → detect entity (A-04) → normalize (A-06) → validate + reject (A-07)
    → upsert (A-08) → record ingest_run → IngestResult

Each file is written inside one SQLite savepoint: it is stored completely (valid rows
+ reject records) or, on an unexpected error, not at all. Rejects get an ``ingest_reject``
row, a WARN ``ingest.row_rejected`` log and an ``ingest_rows_total`` increment. Re-ingesting
the same data is idempotent: rows come back as ``unchanged`` (ARCHITECTURE.md §5.3).
"""

from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.contracts import IngestResult, RejectRow
from app.db.conn import connect, init_db
from app.ingest.detect import describe_mismatch, detect_entity
from app.ingest.loaders import Loaded, LoadError, data_pack_dir, load_file
from app.ingest.normalize import normalize
from app.ingest.upsert import upsert
from app.ingest.validate import redact, validate
from app.logging import get_logger
from app.nlp.gazetteer import Gazetteer

log = get_logger("app.ingest")  # B-02 JSON logger (stdout, PII-redacted)

try:  # B-02's Prometheus metrics; a no-op until B-02 is merged into track-a
    from app.metrics import ingest_rows_total as _INGEST_ROWS
except ImportError:  # pragma: no cover - depends on merge state
    _INGEST_ROWS = None

SOURCE_RE = re.compile(r"^(sample|generated|upload|holdout|scenario_[a-e])$")
BOOKKEEPING = {"metrics_eval", "system_state", "holdout"}  # not counted as stored data rows


def _now() -> str:
    # Wall clock: ingest_run bookkeeping only (domain logic uses the simulated clock).
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _count(entity: str, result: str, reason: str, n: int = 1) -> None:
    if _INGEST_ROWS is not None and n:
        _INGEST_ROWS.labels(entity=entity, result=result, reason=reason).inc(n)


def _gazetteer(conn: sqlite3.Connection) -> Gazetteer:
    """Gazetteer from the DB's landmark table once seeded, else from the Data_Pack CSV."""
    rows = [dict(r) for r in conn.execute("SELECT landmark_id, landmark, aliases, dma_id FROM landmark")]
    if rows:
        return Gazetteer.from_rows(rows)
    return Gazetteer.from_csv(data_pack_dir() / "samples" / "landmark_gazetteer.csv")


def _known_dmas(conn: sqlite3.Connection, batch_records: dict, warnings: list[str]) -> set[str]:
    """DMA master list: the DB's dma table (+ DMAs defined in this same file).

    Before the seed has run, fall back to the Data_Pack master CSV so uploads can still be checked.
    """
    known = {r[0] for r in conn.execute("SELECT dma_id FROM dma")}
    known |= {r["dma_id"] for r in batch_records.get("dma", []) if r.get("dma_id")}
    if not known:
        with open(data_pack_dir() / "samples" / "dma_master.csv", encoding="utf-8", newline="") as fh:
            known = {r["dma_id"] for r in csv.DictReader(fh)}
        warnings.append("DMA master list not seeded yet; checked DMA ids against Data_Pack dma_master.csv")
    return known


def _record_rejects(conn: sqlite3.Connection, run_id: int, entity: str, file: str,
                    rejects: list[tuple[str, RejectRow, dict]]) -> None:
    for table, rej, rec in rejects:
        raw = redact(json.dumps({k: val for k, val in rec.items() if not k.startswith("_")},
                                ensure_ascii=False, default=str))
        conn.execute(
            "INSERT INTO ingest_reject(ingest_id, row_no, field, reason, message, raw) VALUES (?,?,?,?,?,?)",
            (run_id, rej.row_no, rej.field, rej.reason, rej.message, raw),
        )
        log.warning(f"rejected row {rej.row_no} of {file} ({entity}/{table}): {rej.reason}"
                    f"{f' on {rej.field}' if rej.field else ''}", extra={"event": "ingest.row_rejected"})
        _count(entity, "rejected", rej.reason)


def _process(entity: str, loaded: Loaded, source: str, conn: sqlite3.Connection,
             result: IngestResult, run_id: int) -> None:
    """Normalize (A-06) → validate (A-07) → upsert (A-08), all writes in one savepoint."""
    gaz = _gazetteer(conn) if entity == "citizen_reports" else None
    batch = normalize(entity, loaded, source, gazetteer=gaz)
    result.warnings.extend(batch.warnings)
    known = _known_dmas(conn, batch.records, result.warnings)
    v = validate(batch.records, known, str(data_pack_dir() / "schemas"))
    data_tables = {t: len(r) for t, r in v.valid.items() if t not in BOOKKEEPING}
    n_valid = sum(data_tables.values())
    counts = ", ".join(f"{t}={n}" for t, n in sorted(data_tables.items())) or "none"
    result.warnings.append(f"{n_valid} valid row(s) ({counts}), {len(v.rejects)} rejected by validation")

    master_loaded = conn.execute("SELECT 1 FROM dma LIMIT 1").fetchone() is not None
    store = v.valid
    if n_valid and not master_loaded and entity != "dma_master":
        result.error = "DMA master list not loaded yet: ingest samples/dma_master.csv first (or run the seed)"
        store = {}  # still record the validation rejects below

    conn.execute("SAVEPOINT ingest_file")
    try:
        up = upsert(conn, store, source, run_id)
        rejects = v.rejects + up.rejects
        _record_rejects(conn, run_id, entity, result.file, rejects)
        conn.execute("RELEASE ingest_file")
    except Exception as e:  # never leave a half-written file behind
        conn.execute("ROLLBACK TO ingest_file")
        conn.execute("RELEASE ingest_file")
        log.exception(f"ingest of {result.file} failed; nothing stored", extra={"event": "ingest.failed"})
        result.error = f"ingest failed, nothing stored: {type(e).__name__}: {e}"
        return
    result.warnings.extend(up.warnings)
    result.accepted, result.unchanged = up.accepted, up.unchanged
    result.rejects = [rej for _, rej, _ in rejects]
    result.rejected = len(result.rejects)
    _count(entity, "accepted", "", up.accepted)
    _count(entity, "unchanged", "", up.unchanged)
    stored = ", ".join(f"{t} +{c['accepted']}/={c['unchanged']}" for t, c in sorted(up.by_table.items())) or "nothing"
    result.warnings.append(f"stored: {stored} (accepted {up.accepted}, unchanged {up.unchanged}, "
                           f"rejected {result.rejected})")


def ingest_file(path: str | os.PathLike, source: str, conn: sqlite3.Connection | None = None, *,
                display_name: str | None = None) -> IngestResult:
    """Ingest one file and return what happened. Never raises for bad input files.

    ``display_name`` is the name shown in ``ingest_run``, reject rows and logs (e.g. the original
    upload name when the route saved the bytes to a temp file). Defaults to the file's own name.
    """
    if not SOURCE_RE.match(source):
        raise ValueError(f"invalid source {source!r}")  # caller bug, not bad data
    p = Path(path)
    result = IngestResult(file=Path(display_name).name if display_name else p.name, source=source)
    own_conn = conn is None
    if own_conn:
        conn = connect()
        init_db(conn)
    run_id = conn.execute(
        "INSERT INTO ingest_run(file, source, started_at) VALUES (?,?,?)", (result.file, source, _now())
    ).lastrowid
    result.run_id = run_id
    try:
        loaded = load_file(p)
        result.warnings.extend(loaded.warnings)
        entity = detect_entity(loaded)
        if entity is None:
            result.error = describe_mismatch(loaded)
        else:
            result.entity = entity
            _process(entity, loaded, source, conn, result, run_id)
    except LoadError as e:
        result.error = str(e)
    finally:
        conn.execute(
            "UPDATE ingest_run SET entity=?, finished_at=?, accepted=?, unchanged=?, rejected=?, warnings=?,"
            " error=? WHERE id=?",
            (result.entity, _now(), result.accepted, result.unchanged, result.rejected,
             json.dumps(result.warnings, ensure_ascii=False), result.error, run_id),
        )
        if own_conn:
            conn.close()
    log.info(f"{result.file} ({result.entity}, {source}): accepted {result.accepted}, unchanged "
             f"{result.unchanged}, rejected {result.rejected}{f', error: {result.error}' if result.error else ''}",
             extra={"event": "ingest.completed"})
    return result
