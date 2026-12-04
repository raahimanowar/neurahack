"""Ingest entry point (ARCHITECTURE.md §5; PLAN.md §3.1).

Every path into the system (upload, scenario replay, CLI via HTTP, boot seed)
calls :func:`ingest_file`. Pipeline:

    load (A-04) → detect entity (A-04) → normalize (A-06) → validate + reject (A-07)
    → upsert (A-08) → record ingest_run → IngestResult

Done so far: load, detection, normalization, validation, reject bookkeeping
(``ingest_reject`` rows + a WARN log + ``ingest_rows_total`` per reject).
Until A-08 lands, valid rows are **not stored** and ``accepted`` stays 0; the result
says so explicitly and never claims rows were accepted.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.contracts import IngestResult
from app.db.conn import connect, init_db
from app.ingest.detect import describe_mismatch, detect_entity
from app.ingest.loaders import Loaded, LoadError, data_pack_dir, load_file
from app.ingest.normalize import normalize
from app.ingest.validate import Validated, redact, validate
from app.nlp.gazetteer import Gazetteer

log = logging.getLogger("app.ingest")

try:  # B-02's Prometheus metrics; a no-op until B-02 is merged into track-a
    from app.metrics import ingest_rows_total as _INGEST_ROWS
except ImportError:  # pragma: no cover - depends on merge state
    _INGEST_ROWS = None

SOURCE_RE = re.compile(r"^(sample|generated|upload|holdout|scenario_[a-e])$")
PIPELINE_PENDING = "valid rows not stored yet: upsert arrives in A-08"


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


def _record_rejects(conn: sqlite3.Connection, run_id: int, entity: str, file: str, v: Validated) -> None:
    for table, rej, rec in v.rejects:
        raw = redact(json.dumps({k: val for k, val in rec.items() if not k.startswith("_")},
                                ensure_ascii=False, default=str))
        conn.execute(
            "INSERT INTO ingest_reject(ingest_id, row_no, field, reason, message, raw) VALUES (?,?,?,?,?,?)",
            (run_id, rej.row_no, rej.field, rej.reason, rej.message, raw),
        )
        log.warning("ingest.row_rejected", extra={"event": "ingest.row_rejected", "file": file,
                    "entity": entity, "table": table, "row_no": rej.row_no, "field": rej.field,
                    "reason": rej.reason})
        _count(entity, "rejected", rej.reason)


def _process(entity: str, loaded: Loaded, source: str, conn: sqlite3.Connection,
             result: IngestResult, run_id: int) -> Validated:
    """Normalize (A-06) → validate (A-07) → upsert (A-08)."""
    gaz = _gazetteer(conn) if entity == "citizen_reports" else None
    batch = normalize(entity, loaded, source, gazetteer=gaz)
    result.warnings.extend(batch.warnings)
    known = _known_dmas(conn, batch.records, result.warnings)
    v = validate(batch.records, known, str(data_pack_dir() / "schemas"))
    result.rejects = [rej for _, rej, _ in v.rejects]
    result.rejected = len(result.rejects)
    _record_rejects(conn, run_id, entity, result.file, v)
    data_tables = {t: len(r) for t, r in v.valid.items() if t not in ("metrics_eval", "system_state")}
    n_valid = sum(data_tables.values())
    counts = ", ".join(f"{t}={n}" for t, n in sorted(data_tables.items())) or "none"
    result.warnings.append(f"{n_valid} valid row(s) ({counts}), {result.rejected} rejected; {PIPELINE_PENDING}")
    return v


def ingest_file(path: str | os.PathLike, source: str, conn: sqlite3.Connection | None = None) -> IngestResult:
    """Ingest one file and return what happened. Never raises for bad input files."""
    if not SOURCE_RE.match(source):
        raise ValueError(f"invalid source {source!r}")  # caller bug, not bad data
    p = Path(path)
    result = IngestResult(file=p.name, source=source)
    own_conn = conn is None
    if own_conn:
        conn = connect()
        init_db(conn)
    run_id = conn.execute(
        "INSERT INTO ingest_run(file, source, started_at) VALUES (?,?,?)", (p.name, source, _now())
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
    log.info("ingest.completed", extra={"event": "ingest.completed", "file": result.file,
             "entity": result.entity, "source": source, "accepted": result.accepted,
             "unchanged": result.unchanged, "rejected": result.rejected, "error": result.error})
    return result
