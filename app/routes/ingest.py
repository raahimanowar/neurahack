"""POST /api/v1/ingest/upload and ingest run/reject listings (B-08).

Uploads are limited to 5 MB of `.csv`/`.json`, go through the single
`ingest_file()` entry point (ARCHITECTURE.md §5.1) in a worker thread, and are
followed by a recompute so the queue reflects the new data (§4 step 2).
The file is staged under its original base name in a private temp directory, so
`ingest_run`, reject rows and logs show `invalid_ingest.csv`, not `tmpXXXX.csv`.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app import runtime
from app.db import conn as db
from app.ingest import ingest_file

router = APIRouter()
MAX_UPLOAD = 5 * 1024 * 1024
SUFFIXES = {".csv", ".json"}
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_name(filename: str) -> str:
    """Base name only, restricted to a portable character set."""
    base = Path(filename.replace("\\", "/")).name
    cleaned = _UNSAFE.sub("_", base).strip("._") or "upload"
    return cleaned[:120]


@router.post("/ingest/upload")
async def upload(file: UploadFile = File(...)) -> dict:
    filename = file.filename or ""
    suffix = Path(filename).suffix.lower()
    if suffix not in SUFFIXES:
        raise HTTPException(status_code=415, detail="only .csv and .json files are accepted")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="upload exceeds 5 MB")
    name = safe_name(filename)
    if not name.lower().endswith(suffix):
        name += suffix
    staging = Path(tempfile.mkdtemp(prefix="ingest-"))
    try:
        path = staging / name
        path.write_bytes(data)
        result = await run_in_threadpool(ingest_file, path, "upload")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if result.error is None and result.accepted:
        await run_in_threadpool(runtime.recompute, "ingest")
    return result.model_dump(mode="json")


@router.get("/ingest/runs")
def ingest_runs() -> list[dict]:
    own = db.connect()
    try:
        rows = own.execute("SELECT * FROM ingest_run ORDER BY id DESC").fetchall()
    finally:
        own.close()
    return [
        {
            "id": row["id"], "file": row["file"], "entity": row["entity"],
            "source": row["source"], "started_at": row["started_at"],
            "finished_at": row["finished_at"], "accepted": row["accepted"],
            "unchanged": row["unchanged"], "rejected": row["rejected"],
            "warnings": json.loads(row["warnings"] or "[]"), "error": row["error"],
        }
        for row in rows
    ]


@router.get("/ingest/runs/{run_id}/rejects")
def ingest_rejects(run_id: int) -> list[dict]:
    own = db.connect()
    try:
        exists = own.execute("SELECT 1 FROM ingest_run WHERE id = ?", (run_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="unknown ingest run")
        rows = own.execute(
            "SELECT row_no, field, reason, message FROM ingest_reject "
            "WHERE ingest_id = ? ORDER BY row_no", (run_id,)
        ).fetchall()
    finally:
        own.close()
    return [
        {"row_no": row["row_no"], "field": row["field"],
         "reason": row["reason"], "message": row["message"]}
        for row in rows
    ]
