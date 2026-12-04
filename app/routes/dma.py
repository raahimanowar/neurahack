"""GET /api/v1/dma/{id} — precomputed per-DMA detail (ARCHITECTURE.md §4 step 5).

The engine precomputes series, baseline, role outputs and the case summary at
recompute, so the normal path is a memory read (10 % of the load test, §13).
Only before the engine exists (fixtures / early merges) is a minimal detail
built from the DMA master row.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app import runtime
from app.cases.service import case_summary
from app.contracts import DmaDetail
from app.db import conn as db

router = APIRouter()


@router.get("/dma/{dma_id}")
async def dma_detail(dma_id: str) -> Response:
    precomputed = runtime.detail(dma_id)
    if precomputed is not None:
        return Response(content=runtime.as_json("dma:" + dma_id, precomputed), media_type="application/json")
    stub = await run_in_threadpool(_stub, dma_id)  # early merges only: reads the DB
    return Response(content=stub.model_dump_json(), media_type="application/json")


def _stub(dma_id: str) -> DmaDetail:
    snapshot = runtime.snapshot()
    assessment = None
    if snapshot is not None:
        assessment = next(
            (item for item in [*snapshot.items, *snapshot.unranked] if item.dma_id == dma_id),
            None,
        )
    own = db.connect()
    try:
        row = own.execute("SELECT * FROM dma WHERE dma_id = ?", (dma_id,)).fetchone()
        if row is None and assessment is None:
            raise HTTPException(status_code=404, detail="unknown DMA")
        return DmaDetail(
            dma_id=dma_id,
            name=row["name"] if row else dma_id,
            zone_code=row["zone_code"] if row else dma_id[4:7],
            assessment=assessment,
            case=case_summary(own, dma_id),
        )
    finally:
        own.close()
