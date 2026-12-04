"""GET /api/v1/map — offline GeoJSON with rank band and degraded flags (B-06)."""

from __future__ import annotations

import json
from contextlib import closing

from fastapi import APIRouter

from app.db import conn as db
from app.routes.queue import current_snapshot

router = APIRouter()


def _assessment(dma_id: str):
    snapshot = current_snapshot()
    if snapshot is None:
        return None
    return next(
        (item for item in [*snapshot.items, *snapshot.unranked]
         if item.dma_id == dma_id),
        None,
    )


@router.get("/map")
def map_data() -> dict:
    features = []
    own = db.connect()
    try:
        rows = own.execute("SELECT * FROM dma ORDER BY dma_id").fetchall()
        for row in rows:
            geom = json.loads(row["geom_json"]) if row["geom_json"] else {
                "type": "Point", "coordinates": [row["centroid_lon"], row["centroid_lat"]],
            }
            item = _assessment(row["dma_id"])
            degraded = bool(
                item and (item.evidence_frozen_at or
                          any(f.status != "ok" for f in item.factors.values()))
            )
            features.append({
                "type": "Feature",
                "properties": {
                    "dma_id": row["dma_id"],
                    "name": row["name"],
                    "approx": geom["type"] == "Point",
                    "rank": item.rank if item else None,
                    "rank_band": "high" if item and item.rank and item.rank <= 2 else "normal",
                    "degraded": degraded,
                    "confidence_label": item.confidence_label if item else None,
                },
                "geometry": geom,
            })
    finally:
        own.close()
    return {"type": "FeatureCollection", "features": features}
