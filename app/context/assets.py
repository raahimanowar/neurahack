"""Read-only synthetic asset topology graph (brief §6 Optional).

Combines real entities from SQLite (``dma``, ``sensor_feed``, ``critical_site``,
``work_order``) with clearly labelled synthetic upstream supply nodes (trunk
headers and read-only isolation valves, ``source="synthetic_topology"``) so an
operator can inspect upstream/downstream context for any DMA.

Hard boundary: strictly read-only (``read_only: true``, every valve has
``controllable: false``). The platform never operates or actuates physical valves.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from app.contracts import QueueSnapshot

SOURCE_LABEL = "synthetic_topology"

# Synthetic upstream trunk headers grouped by real Dhaka zone geography.
_ZONE_SUPPLY: dict[str, tuple[str, str, str]] = {
    # zone_code -> (source_id, source_label, trunk_name)
    "GUL": ("SRC-WEST", "West Trunk Pump Station (synthetic)", "Beribadh-Dhanmondi 600mm trunk"),
    "DHN": ("SRC-WEST", "West Trunk Pump Station (synthetic)", "Beribadh-Dhanmondi 600mm trunk"),
    "MDP": ("SRC-NORTH", "North-West Feeder Header (synthetic)", "Mirpur-Pallabi 500mm feeder"),
    "UTT": ("SRC-NORTH", "North-West Feeder Header (synthetic)", "Uttara Sector 7 450mm feeder"),
    "JTR": ("SRC-SOUTH", "South-East Treatment Header (synthetic)", "Jatrabari-Old Dhaka 600mm trunk"),
    "BRD": ("SRC-SOUTH", "South-East Treatment Header (synthetic)", "Jatrabari-Old Dhaka 600mm trunk"),
    "MOT": ("SRC-SOUTH", "South-East Treatment Header (synthetic)", "Motijheel 400mm branch"),
}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_asset_graph(
    conn: sqlite3.Connection,
    snapshot: QueueSnapshot | None,
    as_of: datetime,
    *,
    dma_id: str | None = None,
) -> dict:
    """Return a read-only asset graph (full network or focused on one DMA)."""
    dmas = [dict(r) for r in conn.execute("SELECT * FROM dma ORDER BY dma_id").fetchall()]
    if dma_id is not None:
        dmas = [d for d in dmas if d["dma_id"] == dma_id]
        if not dmas:
            raise KeyError(dma_id)

    dma_ids = {d["dma_id"] for d in dmas}
    sensors = [
        dict(r)
        for r in conn.execute("SELECT * FROM sensor_feed ORDER BY sensor_id").fetchall()
        if r["dma_id"] in dma_ids
    ]
    sites = [
        dict(r)
        for r in conn.execute("SELECT * FROM critical_site ORDER BY site_id").fetchall()
        if r["dma_id"] in dma_ids
    ]
    open_wos: dict[str, list[str]] = {}
    for row in conn.execute(
        "SELECT wo_id, dma_id, status FROM work_order WHERE status != 'closed' ORDER BY wo_id"
    ).fetchall():
        if row["dma_id"] in dma_ids:
            open_wos.setdefault(row["dma_id"], []).append(row["wo_id"])

    by_dma = {}
    if snapshot is not None:
        for item in [*snapshot.items, *snapshot.unranked]:
            by_dma[item.dma_id] = item

    nodes: list[dict] = []
    edges: list[dict] = []
    seen_sources: set[str] = set()

    for d in dmas:
        did = d["dma_id"]
        zone = d["zone_code"]
        src_id, src_label, trunk = _ZONE_SUPPLY.get(
            zone, ("SRC-CITY", "City Supply Header (synthetic)", "Zone trunk main")
        )
        if src_id not in seen_sources:
            seen_sources.add(src_id)
            nodes.append({
                "id": src_id,
                "kind": "source",
                "label": src_label,
                "source": SOURCE_LABEL,
                "controllable": False,
                "meta": {"trunk": trunk},
            })

        valve_id = f"VLV-{did.removeprefix('DMA-')}"
        nodes.append({
            "id": valve_id,
            "kind": "valve",
            "label": f"Inlet boundary valve {valve_id}",
            "dma_id": did,
            "source": SOURCE_LABEL,
            "controllable": False,
            "meta": {"role": "district_inlet_boundary", "control": "read_only_manual_field"},
        })
        edges.append({
            "from": src_id,
            "to": valve_id,
            "kind": "feeds",
            "label": trunk,
            "source": SOURCE_LABEL,
        })

        item = by_dma.get(did)
        degraded = bool(item and item.evidence_frozen_at) or any(
            s["dma_id"] == did and s["feed_status"] in ("stale", "offline") for s in sensors
        )
        nodes.append({
            "id": did,
            "kind": "dma",
            "label": d["name"],
            "dma_id": did,
            "zone_code": zone,
            "source": "sample",
            "controllable": False,
            "meta": {
                "population_est": d["population_est"],
                "pipe_km_est": d["pipe_km_est"],
                "rank": item.rank if item else None,
                "priority": item.priority if item else None,
                "confidence_label": item.confidence_label if item else None,
                "review_required": item.review_required if item else False,
                "degraded": degraded,
                "open_work_orders": open_wos.get(did, []),
            },
        })
        edges.append({
            "from": valve_id,
            "to": did,
            "kind": "isolates_readonly",
            "label": f"{d['pipe_km_est']} km network",
            "source": SOURCE_LABEL,
        })

    for s in sensors:
        nodes.append({
            "id": s["sensor_id"],
            "kind": "sensor",
            "label": s["sensor_id"],
            "dma_id": s["dma_id"],
            "source": s.get("source") or "sample",
            "controllable": False,
            "meta": {
                "feed_status": s["feed_status"],
                "last_live_at": s["last_live_at"],
            },
        })
        edges.append({
            "from": s["dma_id"],
            "to": s["sensor_id"],
            "kind": "monitored_by",
            "label": f"pressure ({s['feed_status']})",
            "source": "sample",
        })

    for site in sites:
        nodes.append({
            "id": site["site_id"],
            "kind": "critical_site",
            "label": site["name"],
            "dma_id": site["dma_id"],
            "source": "sample",
            "controllable": False,
            "meta": {"site_type": site["site_type"]},
        })
        edges.append({
            "from": site["dma_id"],
            "to": site["site_id"],
            "kind": "serves",
            "label": site["site_type"],
            "source": "sample",
        })

    return {
        "as_of": _iso(as_of),
        "scope_dma_id": dma_id,
        "read_only": True,
        "source": SOURCE_LABEL,
        "note": "Read-only synthetic upstream topology merged with live DMAs, sensors, and critical sites. No valve control.",
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "sources": sum(1 for n in nodes if n["kind"] == "source"),
            "valves": sum(1 for n in nodes if n["kind"] == "valve"),
            "dmas": sum(1 for n in nodes if n["kind"] == "dma"),
            "sensors": sum(1 for n in nodes if n["kind"] == "sensor"),
            "critical_sites": sum(1 for n in nodes if n["kind"] == "critical_site"),
        },
        "nodes": nodes,
        "edges": edges,
    }
