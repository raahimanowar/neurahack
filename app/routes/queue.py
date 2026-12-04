"""GET /api/v1/queue — served from the in-memory snapshot (B-06)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

from app import runtime
from app.contracts import QueueSnapshot

router = APIRouter()


def current_snapshot() -> QueueSnapshot | None:
    """Dev fixture, else the engine's in-memory snapshot, else None (see app.runtime)."""
    return runtime.snapshot()


@router.get("/queue")
async def queue() -> Response:
    """Load-test target: cached JSON bytes of the current snapshot, no threadpool hop."""
    snapshot = current_snapshot()
    if snapshot is None:
        return JSONResponse(
            status_code=503,
            content={"error": "snapshot_unavailable", "message": "Waiting for the first recompute"},
        )
    return Response(content=runtime.as_json("queue", snapshot), media_type="application/json")
