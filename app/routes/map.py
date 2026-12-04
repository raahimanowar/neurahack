"""GET /api/v1/map — offline GeoJSON with rank band and degraded flags (B-06)."""

from __future__ import annotations

import json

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


def _band(item) -> str:
    """Rank band for the fill (DESIGN.md §4 Map): top 2 / top 4 / rest / unranked."""
    if item is None or item.rank is None:
        return "none"
    return "high" if item.rank <= 2 else ("medium" if item.rank <= 4 else "low")


@router.get("/map")
def map_data() -> dict:
    """GeoJSON: 2 real polygons + `approx` centroid points, with rank band and the
    per-DMA degraded flag (stale/offline pressure feed or frozen evidence, §3.4),
    plus `context` (critical sites and landmarks) for orientation."""
    features = []
    own = db.connect()
    try:
        feeds = {row["dma_id"]: dict(row) for row in own.execute(
            "SELECT dma_id, feed_status, last_live_at FROM sensor_feed")}
        rows = own.execute("SELECT * FROM dma ORDER BY dma_id").fetchall()
        for row in rows:
            geom = json.loads(row["geom_json"]) if row["geom_json"] else {
                "type": "Point", "coordinates": [row["centroid_lon"], row["centroid_lat"]],
            }
            item = _assessment(row["dma_id"])
            feed = feeds.get(row["dma_id"], {})
            feed_status = feed.get("feed_status") or "none"
            degraded = feed_status in ("stale", "offline") or bool(item and item.evidence_frozen_at)
            features.append({
                "type": "Feature",
                "properties": {
                    "dma_id": row["dma_id"],
                    "name": row["name"],
                    "approx": geom["type"] == "Point",
                    "centroid": [row["centroid_lon"], row["centroid_lat"]],
                    "rank": item.rank if item else None,
                    "rank_band": _band(item),
                    "priority": round(item.priority, 4) if item else None,
                    "degraded": degraded,
                    "feed_status": feed_status,
                    "last_live_at": feed.get("last_live_at"),
                    "review_required": bool(item and item.review_required),
                    "confidence_label": item.confidence_label if item else None,
                },
                "geometry": geom,
            })
        context = _context(own)
    finally:
        own.close()
    # `context` is a GeoJSON foreign member: offline reference points (critical sites,
    # landmarks) so the map has a sense of place without basemap tiles.
    return {"type": "FeatureCollection", "features": features, "context": context}


def _context(own) -> dict:
    sites = [
        {"id": r["site_id"], "name": r["name"], "type": r["site_type"], "dma_id": r["dma_id"],
         "lon": r["lon"], "lat": r["lat"]}
        for r in own.execute("SELECT * FROM critical_site ORDER BY site_id")
    ]
    landmarks = [
        {"id": r["landmark_id"], "name": r["landmark"], "dma_id": r["dma_id"],
         "lon": r["lon"], "lat": r["lat"]}
        for r in own.execute("SELECT * FROM landmark ORDER BY landmark_id")
    ]
    return {"sites": sites, "landmarks": landmarks}
