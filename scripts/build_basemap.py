"""Build the offline basemap (web/vendor/dhaka-basemap.geojson) from an Overpass export.

The map has no tiles (DESIGN.md §4 Map): this one-off build turns an OpenStreetMap extract
of the DMA area into a small GeoJSON the browser loads from disk. It is run by hand, never
by the app, so the app stays fully offline.

    python scripts/build_basemap.py RAW_OVERPASS.json [OUT.geojson]

The Overpass query (bbox 23.69,90.33,23.89,90.47) is recorded in web/vendor/SOURCES.md.
Data © OpenStreetMap contributors, ODbL 1.0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BBOX = (90.33, 23.69, 90.47, 23.89)  # west, south, east, north
TOLERANCE = {"major": 0.00006, "minor": 0.00009, "rail": 0.00008, "waterway": 0.00008, "water": 0.00010}
DIGITS = 5  # ~1 m
MIN_WATER_DEG2 = 2.5e-7  # ≈ 0.3 ha: smaller ponds are invisible at city zoom
MAJOR = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}


def _inside(pt: tuple[float, float]) -> bool:
    w, s, e, n = BBOX
    return w <= pt[0] <= e and s <= pt[1] <= n


def _area(ring: list) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))) / 2


def _perp(p, a, b) -> float:
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
    return ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** 0.5


def simplify(points: list, tol: float) -> list:
    """Douglas–Peucker, iterative (long rivers would hit the recursion limit)."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = 0.0, None
        for k in range(i + 1, j):
            d = _perp(points[k], points[i], points[j])
            if d > best:
                best, idx = d, k
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [p for p, k in zip(points, keep) if k]


def _round(points: list) -> list:
    out = []
    for x, y in points:
        p = [round(x, DIGITS), round(y, DIGITS)]
        if not out or out[-1] != p:
            out.append(p)
    return out


def clip_line(points: list) -> list[list]:
    """Split a line into the runs that touch the bbox (keeps one point either side)."""
    runs, run = [], []
    for i, p in enumerate(points):
        near = _inside(p) or (i > 0 and _inside(points[i - 1])) or (i + 1 < len(points) and _inside(points[i + 1]))
        if near:
            run.append(p)
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    return [r for r in runs if len(r) >= 2]


def _geom(el) -> list:
    return [(g["lon"], g["lat"]) for g in el.get("geometry") or [] if g]


def join_rings(segments: list[list]) -> list[list]:
    """Join relation member ways end to end into closed rings."""
    segs = [s[:] for s in segments if len(s) >= 2]
    rings = []
    while segs:
        ring = segs.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    ring += s[1:]
                elif s[-1] == ring[-1]:
                    ring += s[::-1][1:]
                elif s[-1] == ring[0]:
                    ring = s[:-1] + ring
                elif s[0] == ring[0]:
                    ring = s[::-1][:-1] + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def feature(kind: str, geometry: dict) -> dict:
    return {"type": "Feature", "properties": {"kind": kind}, "geometry": geometry}


def build(raw: dict) -> dict:
    features = []

    def add_line(kind: str, pts: list) -> None:
        for run in clip_line(pts):
            line = _round(simplify(run, TOLERANCE[kind]))
            if len(line) >= 2:
                features.append(feature(kind, {"type": "LineString", "coordinates": line}))

    def add_polygon(rings: list[list]) -> None:
        out = []
        for ring in rings:
            if not any(_inside(p) for p in ring) or _area(ring) < MIN_WATER_DEG2:
                continue
            r = _round(simplify(ring, TOLERANCE["water"]))
            if len(r) >= 4 and r[0] == r[-1]:
                out.append(r)
        if out:
            features.append(feature("water", {"type": "Polygon", "coordinates": out}))

    for el in raw.get("elements", []):
        tags = el.get("tags") or {}
        if el["type"] == "way":
            pts = _geom(el)
            if len(pts) < 2:
                continue
            if tags.get("natural") == "water" and pts[0] == pts[-1]:
                add_polygon([pts])
            elif "highway" in tags:
                add_line("major" if tags["highway"] in MAJOR else "minor", pts)
            elif tags.get("railway") == "rail":
                add_line("rail", pts)
            elif "waterway" in tags:
                add_line("waterway", pts)
        elif el["type"] == "relation" and tags.get("natural") == "water":
            outers = [_geom(m) for m in el.get("members", []) if m.get("role") in ("outer", "")]
            add_polygon(join_rings(outers))

    order = {"water": 0, "waterway": 1, "minor": 2, "rail": 3, "major": 4}
    features.sort(key=lambda f: order[f["properties"]["kind"]])
    return {
        "type": "FeatureCollection",
        "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
        "bbox": list(BBOX),
        "features": features,
    }


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    raw = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "web" / "vendor" / "dhaka-basemap.geojson"
    data = build(raw)
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    kinds = {}
    for f in data["features"]:
        kinds[f["properties"]["kind"]] = kinds.get(f["properties"]["kind"], 0) + 1
    print(f"{out}: {out.stat().st_size / 1024:.0f} KB, {len(data['features'])} features {kinds}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
