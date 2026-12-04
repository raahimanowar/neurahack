"""Ingest entry point (ARCHITECTURE.md §5; PLAN.md §3.1).

Every path into the system (upload, scenario replay, CLI via HTTP, boot seed)
calls :func:`ingest_file`. Pipeline:

    load (A-04) → detect entity (A-04) → normalize (A-06) → validate + reject (A-07)
    → upsert (A-08) → record ingest_run → IngestResult

A-04 implements load, detection and the ``ingest_run`` bookkeeping. Until A-06–A-08
land, the result reports how many rows were read and says that nothing was written
(``accepted`` stays 0); it never claims rows were accepted.
"""

from __future__ import annotations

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
from app.ingest.normalize import NormalizedBatch, normalize
from app.nlp.gazetteer import Gazetteer

log = logging.getLogger("app.ingest")

SOURCE_RE = re.compile(r"^(sample|generated|upload|holdout|scenario_[a-e])$")
PIPELINE_PENDING = "rows read but not stored: validate/upsert arrive in A-07..A-08"


def _now() -> str:
    # Wall clock: ingest_run bookkeeping only (domain logic uses the simulated clock).
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _gazetteer(conn: sqlite3.Connection) -> Gazetteer:
    """Gazetteer from the DB's landmark table once seeded, else from the Data_Pack CSV."""
    rows = [dict(r) for r in conn.execute("SELECT landmark_id, landmark, aliases, dma_id FROM landmark")]
    if rows:
        return Gazetteer.from_rows(rows)
    return Gazetteer.from_csv(data_pack_dir() / "samples" / "landmark_gazetteer.csv")


def _process(entity: str, loaded: Loaded, source: str, conn: sqlite3.Connection,
             result: IngestResult) -> NormalizedBatch:
    """Normalize (A-06) → validate (A-07) → upsert (A-08)."""
    gaz = _gazetteer(conn) if entity == "citizen_reports" else None
    batch = normalize(entity, loaded, source, gazetteer=gaz)
    result.warnings.extend(batch.warnings)
    counts = ", ".join(f"{t}={len(r)}" for t, r in sorted(batch.records.items())) or "nothing"
    result.warnings.append(f"normalized {len(loaded.rows)} row(s) → {counts}; {PIPELINE_PENDING}")
    return batch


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
    started = _now()
    try:
        loaded = load_file(p)
        result.warnings.extend(loaded.warnings)
        entity = detect_entity(loaded)
        if entity is None:
            result.error = describe_mismatch(loaded)
        else:
            result.entity = entity
            _process(entity, loaded, source, conn, result)
    except LoadError as e:
        result.error = str(e)
    finally:
        cur = conn.execute(
            "INSERT INTO ingest_run(file, entity, source, started_at, finished_at, accepted, unchanged,"
            " rejected, warnings, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (result.file, result.entity, source, started, _now(), result.accepted, result.unchanged,
             result.rejected, json.dumps(result.warnings, ensure_ascii=False), result.error),
        )
        result.run_id = cur.lastrowid
        if own_conn:
            conn.close()
    log.info("ingest.completed", extra={"event": "ingest.completed", "file": result.file,
             "entity": result.entity, "source": source, "accepted": result.accepted,
             "unchanged": result.unchanged, "rejected": result.rejected, "error": result.error})
    return result
