"""GET /api/v1/dma/{id} — precomputed detail (B-06)."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from app.cases.service import case_summary
from app.contracts import DmaDetail
from app.db import conn as db
from app.routes.queue import current_snapshot

router = APIRouter()


def _utc(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@router.get("/dma/{dma_id}")
def dma_detail(dma_id: str) -> dict:
    snapshot = current_snapshot()
    assessment = None
    if snapshot is not None:
        assessment = next(
            (item for item in [*snapshot.items, *snapshot.unranked]
             if item.dma_id == dma_id),
            None,
        )
    own = db.connect()
    try:
        row = own.execute("SELECT * FROM dma WHERE dma_id = ?", (dma_id,)).fetchone()
        if row is None and assessment is None:
            raise HTTPException(status_code=404, detail="unknown DMA")
        detail = DmaDetail(
            dma_id=dma_id,
            name=row["name"] if row else dma_id,
            zone_code=row["zone_code"] if row else dma_id[4:7],
            assessment=assessment,
            series=[],
            baseline={},
            role_outputs=[],
            case=case_summary(own, dma_id),
        )
        return detail.model_dump(mode="json")
    finally:
        own.close()
