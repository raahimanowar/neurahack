"""POST /api/v1/ingest/upload and ingest run/reject listings (B-08)."""

from __future__ import annotations

import json
import tempfile
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.db import conn as db
from app.ingest import ingest_file

router = APIRouter()
MAX_UPLOAD = 5 * 1024 * 1024
SUFFIXES = {".csv", ".json"}


@router.post("/ingest/upload")
async def upload(file: UploadFile = File(...)) -> dict:
    filename = file.filename or ""
    if Path(filename).suffix.lower() not in SUFFIXES:
        raise HTTPException(status_code=415, detail="only .csv and .json files are accepted")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="upload exceeds 5 MB")
    suffix = Path(filename).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(data)
        temp_path = Path(handle.name)
    try:
        result = ingest_file(temp_path, "upload")
        return result.model_dump(mode="json")
    finally:
        temp_path.unlink(missing_ok=True)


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
