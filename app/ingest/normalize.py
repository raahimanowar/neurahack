"""Normalization of raw ingest rows (ARCHITECTURE.md §5.2; CONTEXT.md §12.5; TASKS.md A-06).

Turns the raw rows of one detected file into typed **records grouped by target table**,
handling every known data-pack quirk:

| Quirk | Handling |
|-------|----------|
| ``data_quality_flags`` is a pipe string in CSV | split on ``|`` → list (unknown flags kept for A-07 to reject) |
| literal ``"null"`` / empty strings | → ``None`` |
| numbers arrive as strings | parsed; unparseable values are **kept as the raw string** so A-07 rejects them as ``not_numeric`` |
| wrong ``language`` labels | ``language_raw`` keeps the label; ``language_detected`` is re-detected (A-05) |
| missing ``dma_id_hint`` | resolved via the gazetteer (hint → landmark → text); ambiguous → ``needs_review`` |
| missing lat/lon | allowed (``None``) |
| Scenario C flag-only overlay | → ``dma_status`` + ``sensor_feed`` records only; **never** ``dma_metric`` |
| Scenario E WO update | → ``work_order_update`` record (merged in A-21 via B's ``sync_work_order``) |
| ``ground_truth_tag`` | moved to ``metrics_eval`` records and **removed** from metric records |
| GeoJSON boundaries | → ``dma_geom`` records (``geom_json`` for ``dma``) |

Every record keeps ``_row`` (data row number, header excluded) so A-07 can report rejects.
No database writes happen here (A-08).
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable

from app.ingest.loaders import Loaded
from app.nlp.banglish import detect_language
from app.nlp.gazetteer import Gazetteer

NULL_STRINGS = {"", "null", "none", "nan"}


@dataclass
class NormalizedBatch:
    entity: str
    records: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    warnings: list[str] = field(default_factory=list)

    def add(self, table: str, record: dict[str, Any]) -> None:
        self.records[table].append(record)

    def count(self, table: str) -> int:
        return len(self.records.get(table, []))


# ---------------------------------------------------------------- value helpers
def clean(v: Any) -> Any:
    """Strip strings; map empty / "null" / "None" / "nan" (any case) to None."""
    if isinstance(v, str):
        s = v.strip()
        return None if s.lower() in NULL_STRINGS else s
    return v


def num(v: Any) -> Any:
    """Parse to float. None stays None; an unparseable value is returned unchanged (A-07 rejects it)."""
    v = clean(v)
    if v is None or isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def integer(v: Any) -> Any:
    f = num(v)
    if isinstance(f, float) and f.is_integer():
        return int(f)
    return f


def flags(v: Any) -> list[str] | None:
    """'stale|estimated' → ['stale', 'estimated']; a JSON list passes through; empty → None."""
    if isinstance(v, list):
        out = [str(x).strip().lower() for x in v if str(x).strip()]
    else:
        s = clean(v)
        if s is None:
            return None
        out = [t.strip().lower() for t in str(s).split("|") if t.strip()]
    deduped = list(dict.fromkeys(out))
    return deduped or None


# ---------------------------------------------------------------- per-entity normalizers
def _dma_master(rows, b, src, ctx):
    for r in rows:
        b.add("dma", {"_row": r["_row"], "dma_id": clean(r.get("dma_id")), "name": clean(r.get("name")),
                      "zone_code": clean(r.get("zone_code")), "centroid_lat": num(r.get("centroid_lat")),
                      "centroid_lon": num(r.get("centroid_lon")), "population_est": integer(r.get("population_est")),
                      "pipe_km_est": num(r.get("pipe_km_est")), "parent_dma_id": clean(r.get("parent_dma_id"))})


def _dma_metrics(rows, b, src, ctx):
    for r in rows:
        dma_id, ts = clean(r.get("dma_id")), clean(r.get("ts"))
        b.add("dma_metric", {"_row": r["_row"], "dma_id": dma_id, "ts": ts,
                             "metered_consumption_kl": num(r.get("metered_consumption_kl")),
                             "night_flow_kl_h": num(r.get("night_flow_kl_h")),
                             "inflow_kl": num(r.get("inflow_kl")),
                             "flags": flags(r.get("data_quality_flags")), "source": src})
        tag = clean(r.get("ground_truth_tag"))
        if tag is not None:  # validation only, never production ranking
            b.add("metrics_eval", {"_row": r["_row"], "dma_id": dma_id, "ts": ts,
                                   "ground_truth_tag": tag, "source": src})


def _citizen_reports(rows, b, src, ctx):
    gaz: Gazetteer | None = ctx.get("gazetteer")
    for r in rows:
        text = clean(r.get("text")) or ""
        lang_raw = clean(r.get("language"))
        lang = detect_language(text)
        rec = {"_row": r["_row"], "report_id": clean(r.get("report_id")), "ts": clean(r.get("ts")),
               "channel": clean(r.get("channel")), "text": text, "language_raw": lang_raw,
               "language_detected": lang, "landmark": clean(r.get("landmark")),
               "dma_id_hint": clean(r.get("dma_id_hint")), "lat": num(r.get("lat")), "lon": num(r.get("lon")),
               "duplicate_of": clean(r.get("duplicate_of")), "cluster_id": None, "source": src,
               "dma_id": None, "dma_source": "none", "needs_review": 1}
        if gaz is not None:
            m = gaz.locate(text=text, landmark=rec["landmark"], dma_id_hint=rec["dma_id_hint"])
            rec.update(dma_id=m.dma_id, dma_source=m.source, needs_review=int(m.needs_review))
            if m.source in ("landmark", "text") and m.dma_id:
                b.warnings.append(f"{rec['report_id']}: mapped to {m.dma_id} via {m.source}")
            elif m.needs_review:
                b.warnings.append(f"{rec['report_id']}: needs review ({m.note or 'no DMA match'})")
        else:
            b.warnings.append(f"{rec['report_id']}: no gazetteer loaded; DMA left for review")
        if text and lang_raw and lang_raw != lang:  # empty text is a validation reject (A-07), not a language
            b.warnings.append(f"{rec['report_id']}: language label '{lang_raw}' re-detected as '{lang}'")
        b.add("citizen_report", rec)


def _work_orders(rows, b, src, ctx):
    for r in rows:
        raw_role = r.get("assignee_role")
        role = clean(raw_role)
        if isinstance(raw_role, str) and raw_role.strip().lower() == "null":
            b.warnings.append(f"{clean(r.get('wo_id'))}: assignee_role \"null\" → null")
        b.add("work_order", {"_row": r["_row"], "wo_id": clean(r.get("wo_id")), "dma_id": clean(r.get("dma_id")),
                             "opened_at": clean(r.get("opened_at")), "type": clean(r.get("type")),
                             "status": clean(r.get("status")), "priority_hint": clean(r.get("priority_hint")),
                             "sla_hours_remaining": num(r.get("sla_hours_remaining")), "assignee_role": role,
                             "closed_at": clean(r.get("closed_at")), "resolution_code": clean(r.get("resolution_code")),
                             "notes": clean(r.get("notes")), "source": src})


def _pressure_events(rows, b, src, ctx):
    for r in rows:
        b.add("pressure_event", {"_row": r["_row"], "event_id": clean(r.get("event_id")),
                                 "dma_id": clean(r.get("dma_id")), "ts_start": clean(r.get("ts_start")),
                                 "ts_end": clean(r.get("ts_end")), "severity": clean(r.get("severity")),
                                 "pressure_kpa": num(r.get("pressure_kpa")), "sensor_id": clean(r.get("sensor_id")),
                                 "feed_status": clean(r.get("feed_status")), "source": src})


def _critical_sites(rows, b, src, ctx):
    for r in rows:
        b.add("critical_site", {"_row": r["_row"], "site_id": clean(r.get("site_id")), "name": clean(r.get("name")),
                                "site_type": clean(r.get("site_type")), "dma_id": clean(r.get("dma_id")),
                                "lat": num(r.get("lat")), "lon": num(r.get("lon"))})


def _crews(rows, b, src, ctx):
    for r in rows:
        b.add("crew", {"_row": r["_row"], "crew_id": clean(r.get("crew_id")), "crew_name": clean(r.get("crew_name")),
                       "crew_type": clean(r.get("crew_type")), "assignee_role": clean(r.get("assignee_role")),
                       "shift": clean(r.get("shift")), "shift_start": clean(r.get("shift_start")),
                       "shift_end": clean(r.get("shift_end")), "status": clean(r.get("status")),
                       "base_zone_code": clean(r.get("base_zone_code")),
                       "max_jobs_per_shift": integer(r.get("max_jobs_per_shift"))})


def _landmark_gazetteer(rows, b, src, ctx):
    for r in rows:
        b.add("landmark", {"_row": r["_row"], "landmark_id": clean(r.get("landmark_id")),
                           "landmark": clean(r.get("landmark")), "aliases": clean(r.get("aliases")),
                           "dma_id": clean(r.get("dma_id")), "lat": num(r.get("lat")), "lon": num(r.get("lon"))})


def _dma_boundaries(rows, b, src, ctx):
    for r in rows:
        geom = r.get("geometry")
        b.add("dma_geom", {"_row": r["_row"], "dma_id": clean(r.get("dma_id")), "name": clean(r.get("name")),
                           "geom_json": json.dumps(geom, separators=(",", ":")) if geom else None})


def _pressure_feed_status(rows, b, src, ctx):
    doc = rows[0] if rows else {}
    status = clean(doc.get("global_ingest_status"))
    if status is not None:
        b.add("system_state", {"_row": 1, "key": "global_ingest_status", "value": status})
    for i, s in enumerate(doc.get("sensors") or [], start=1):
        b.add("sensor_feed", {"_row": i, "sensor_id": clean(s.get("sensor_id")), "dma_id": clean(s.get("dma_id")),
                              "feed_status": clean(s.get("feed_status")),
                              "last_live_at": clean(s.get("last_live_at")), "source": src})
    for i, o in enumerate(doc.get("dma_metric_overlay") or [], start=1):
        # Flags only: the last known metric values and their timestamps are kept untouched.
        b.add("dma_status", {"_row": i, "dma_id": clean(o.get("dma_id")), "ts": clean(o.get("ts")),
                             "flags": flags(o.get("data_quality_flags")), "source": src})


def _work_order_update(rows, b, src, ctx):
    for r in rows:
        b.add("work_order_update", {"_row": r["_row"], "wo_id": clean(r.get("wo_id")),
                                    "status": clean(r.get("status")), "closed_at": clean(r.get("closed_at")),
                                    "resolution_code": clean(r.get("resolution_code")),
                                    "notes": clean(r.get("notes")), "source": src})


def _holdout(rows, b, src, ctx):
    b.warnings.append("holdout_injection is for offline validation only (eval/); never production data")
    for r in rows:
        b.add("holdout", {"_row": r["_row"], "dma_id": clean(r.get("dma_id")), "ts": clean(r.get("ts")),
                          "night_flow_kl_h": num(r.get("night_flow_kl_h")),
                          "ground_truth_tag": clean(r.get("ground_truth_tag"))})


NORMALIZERS: dict[str, Callable] = {
    "dma_master": _dma_master,
    "dma_metrics": _dma_metrics,
    "citizen_reports": _citizen_reports,
    "work_orders": _work_orders,
    "pressure_events": _pressure_events,
    "critical_sites": _critical_sites,
    "crews": _crews,
    "landmark_gazetteer": _landmark_gazetteer,
    "dma_boundaries": _dma_boundaries,
    "pressure_feed_status": _pressure_feed_status,
    "work_order_update": _work_order_update,
    "holdout_injection": _holdout,
}


def normalize(entity: str, loaded: Loaded, source: str, *, gazetteer: Gazetteer | None = None) -> NormalizedBatch:
    """Normalize every row of a detected file into records by target table."""
    batch = NormalizedBatch(entity)
    if entity not in NORMALIZERS:
        raise KeyError(f"no normalizer for entity {entity!r}")
    rows = [{**r, "_row": i} for i, r in enumerate(loaded.rows, start=1)]
    NORMALIZERS[entity](rows, batch, source, {"gazetteer": gazetteer})
    batch.records = dict(batch.records)
    return batch
