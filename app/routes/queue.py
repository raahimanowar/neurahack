"""GET /api/v1/queue — served from the in-memory snapshot (B-06)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import fixtures
from app.contracts import QueueSnapshot

router = APIRouter()


def current_snapshot() -> QueueSnapshot | None:
    """The live snapshot, or a dev fixture; None until A-12's engine lands."""
    return fixtures.current()


@router.get("/queue")
def queue() -> object:
    snapshot = current_snapshot()
    if snapshot is None:
        return JSONResponse(
            status_code=503,
            content={"error": "snapshot_unavailable", "message": "Waiting for the first recompute"},
        )
    return snapshot.model_dump(mode="json")
