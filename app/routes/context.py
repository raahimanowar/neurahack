"""Read-only API routes for optional v1.1 operational context (brief §6 Optional):

- ``GET /api/v1/rainfall``      — synthetic rainfall & waterlogging advisory context
- ``GET /api/v1/schedule``      — multi-shift crew scheduling sketch (suggestion-only)
- ``GET /api/v1/assets/graph``  — read-only synthetic DMA/trunk/valve/sensor/site topology
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.clock import as_of
from app.context.assets import build_asset_graph
from app.context.rainfall import build_rainfall_context
from app.context.schedule import build_crew_schedule
from app.db import conn as db
from app.routes.queue import current_snapshot

router = APIRouter()


@router.get("/rainfall")
def rainfall_context(dma_id: str | None = Query(default=None)) -> dict:
    """Synthetic rainfall and surface-waterlogging context per DMA (advisory only)."""
    own = db.connect()
    try:
        return build_rainfall_context(own, as_of(own), dma_id=dma_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown DMA: {dma_id}") from None
    finally:
        own.close()


@router.get("/schedule")
def crew_schedule() -> dict:
    """24-hour multi-shift crew scheduling sketch (suggestion-only, never auto-dispatched)."""
    own = db.connect()
    try:
        return build_crew_schedule(own, current_snapshot(), as_of(own))
    finally:
        own.close()


@router.get("/assets/graph")
def asset_graph(dma_id: str | None = Query(default=None)) -> dict:
    """Read-only synthetic asset topology graph (no valve actuation/control)."""
    own = db.connect()
    try:
        return build_asset_graph(own, current_snapshot(), as_of(own), dma_id=dma_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown DMA: {dma_id}") from None
    finally:
        own.close()
