"""Synthetic rainfall and surface-waterlogging context per DMA (brief §6 Optional).

Provides clearly labelled synthetic weather context (``source="synthetic_context"``)
plus live correlation against windowed citizen reports that mention rain or surface
waterlogging (e.g. Scenario B's ``RPT-B-0006`` mentioning ``জলাবদ্ধতা``).

Advisory only: never alters R1–R4 scores, fusion rules, or calibrated queue ranks.
Domain time always comes from ``as_of`` (never wall-clock ``datetime.now()``).
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta

from app.fusion import config as cfg
from app.obs.view import parse_ts

GENERATOR_VERSION = "rainfall-1.0"
SOURCE_LABEL = "synthetic_context"

# Multilingual keywords indicating rain / surface waterlogging in citizen complaints.
WATERLOGGING_TERMS = (
    "জলাবদ্ধতা",
    "বৃষ্টি",
    "পানি জমে",
    "জমে আছে",
    "waterlog",
    "waterlogging",
    "rain",
    "storm",
    "drain",
    "puddle",
)

# Deterministic synthetic baseline patterns for the early-December Dhaka scenario window.
# Values are synthetic (mm) and explicitly labelled `source="synthetic_context"`.
_SCENARIO_RAIN: dict[tuple[str, str], tuple[float, float, str]] = {
    # (dma_id, YYYY-MM-DD): (rain_6h_mm, rain_24h_mm, condition_note)
    ("DMA-DHN-003", "2025-12-01"): (
        4.2,
        6.4,
        "Localized brief shower near Dhanmondi 27 — check surface drainage vs. suspected pipe loss.",
    ),
    ("DMA-GUL-014", "2025-12-01"): (
        0.6,
        1.8,
        "Trace embankment drizzle only — insufficient to explain sustained night-flow uplift.",
    ),
    ("DMA-MDP-007", "2025-12-03"): (
        0.0,
        0.0,
        "Dry warm spell (3rd consecutive dry day) — aligns with elevated daytime demand.",
    ),
}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _synthetic_mm(dma_id: str, day_iso: str) -> tuple[float, float, str]:
    preset = _SCENARIO_RAIN.get((dma_id, day_iso))
    if preset is not None:
        return preset
    digest = hashlib.sha256(f"{GENERATOR_VERSION}:{dma_id}:{day_iso}".encode("utf-8")).digest()
    bucket = digest[0] % 10
    if bucket < 7:
        return 0.0, 0.0, "Dry conditions across the last 24 h; no rainfall confounder expected."
    rain_24h = round(0.4 + (digest[1] % 20) * 0.1, 1)
    rain_6h = round(min(rain_24h, (digest[2] % 6) * 0.1), 1)
    return rain_6h, rain_24h, "Trace localized moisture; unlikely to confound DMA meter balance."


def _status_for(rain_24h_mm: float, waterlogging_count: int) -> str:
    if waterlogging_count > 0 or rain_24h_mm >= 5.0:
        return "localized_pooling"
    if rain_24h_mm >= 0.5:
        return "light_shower"
    return "dry"


def _waterlogging_reports(conn: sqlite3.Connection, as_of: datetime, window_h: int) -> dict[str, list[str]]:
    since = as_of - timedelta(hours=window_h)
    found: dict[str, list[str]] = {}
    rows = conn.execute(
        "SELECT report_id, dma_id, ts, text FROM citizen_report WHERE dma_id IS NOT NULL ORDER BY ts, report_id"
    ).fetchall()
    for row in rows:
        ts = parse_ts(row["ts"])
        if not (since <= ts <= as_of):
            continue
        text = (row["text"] or "").lower()
        if any(term in text for term in WATERLOGGING_TERMS):
            found.setdefault(row["dma_id"], []).append(row["report_id"])
    return found


def build_rainfall_context(
    conn: sqlite3.Connection,
    as_of: datetime,
    *,
    dma_id: str | None = None,
) -> dict:
    """Return synthetic labelled rainfall + waterlogging context for one or all DMAs."""
    dmas = conn.execute("SELECT dma_id, name, zone_code FROM dma ORDER BY dma_id").fetchall()
    if dma_id is not None:
        dmas = [d for d in dmas if d["dma_id"] == dma_id]
        if not dmas:
            raise KeyError(dma_id)

    day_iso = as_of.astimezone(UTC).strftime("%Y-%m-%d")
    wl_by_dma = _waterlogging_reports(conn, as_of, cfg.REPORT_WINDOW_H)

    items = []
    for d in dmas:
        did = d["dma_id"]
        rain_6h, rain_24h, note = _synthetic_mm(did, day_iso)
        wl_ids = wl_by_dma.get(did, [])
        status = _status_for(rain_24h, len(wl_ids))
        advisory = note
        if wl_ids:
            advisory = (
                f"{len(wl_ids)} report(s) mention surface waterlogging ({', '.join(wl_ids)}) — "
                f"verify drainage pooling vs. suspected pipe loss. {note}"
            )
        items.append({
            "dma_id": did,
            "name": d["name"],
            "zone_code": d["zone_code"],
            "rain_6h_mm": rain_6h,
            "rain_24h_mm": rain_24h,
            "status": status,
            "waterlogging_reports": wl_ids,
            "advisory": advisory,
            "source": SOURCE_LABEL,
        })

    return {
        "as_of": _iso(as_of),
        "window_hours": cfg.REPORT_WINDOW_H,
        "source": SOURCE_LABEL,
        "generator_version": GENERATOR_VERSION,
        "note": "Synthetic advisory context only — does not alter calibrated fusion scores or ranks.",
        "items": items,
    }
