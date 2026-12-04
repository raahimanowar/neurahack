"""Validation of normalized records + reject reasons (ARCHITECTURE.md §5.4; TASKS.md A-07).

Each record is checked in a fixed order and rejected with the **first** failing reason,
so every bad row gets exactly one clear code:

1. ``missing_required:<field>``  a schema-required field is empty
2. ``not_numeric``               a numeric field holds text (normalization kept it raw)
3. ``invalid_timestamp``         a date-time field isn't ISO-8601 with a timezone
4. ``unknown_flag``              a data-quality flag outside the schema enum
5. ``schema:<field>:<rule>``     anything else the Data_Pack JSON schema rejects
                                 (minimum, enum, pattern, type, maxLength, ...)
6. ``unknown_dma``               the DMA isn't in the master list

``duplicate_key`` / ``conflicting_duplicate`` belong to the upsert step (A-08).

The JSON schemas in ``Data_Pack/schemas`` are the source of truth; records are mapped
back to the schema's field names (e.g. ``flags`` → ``data_quality_flags``) before checking.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from app.contracts import RejectRow
from app.ingest.detect import SchemaInfo, load_schemas

FLAG_ENUM = {"ok", "estimated", "stale", "interpolated", "billing_batch"}
DATETIME_FIELDS = {"ts", "opened_at", "ts_start", "ts_end", "shift_start", "shift_end", "last_live_at", "closed_at"}
NUMERIC_FIELDS = {"metered_consumption_kl", "night_flow_kl_h", "inflow_kl", "centroid_lat", "centroid_lon",
                  "population_est", "pipe_km_est", "lat", "lon", "pressure_kpa", "sla_hours_remaining",
                  "max_jobs_per_shift"}

# target table → (schema name, sub-path inside the schema or None, record→schema field renames)
TABLE_SCHEMA: dict[str, tuple[str, tuple[str, ...] | None, dict[str, str]]] = {
    "dma": ("dma_master", None, {}),
    "dma_metric": ("dma_metrics", None, {"flags": "data_quality_flags"}),
    "citizen_report": ("citizen_reports", None, {"language_raw": "language"}),
    "work_order": ("work_orders", None, {}),
    "pressure_event": ("pressure_events", None, {}),
    "critical_site": ("critical_sites", None, {}),
    "crew": ("crews", None, {}),
    "landmark": ("landmark_gazetteer", None, {}),
    "sensor_feed": ("pressure_feed_status", ("properties", "sensors", "items"), {}),
    "dma_status": ("pressure_feed_status", ("properties", "dma_metric_overlay", "items"), {"flags": "data_quality_flags"}),
    "work_order_update": ("work_order_update", None, {}),
}
# Tables whose dma_id must exist in the master list.
DMA_CHECKED = {"dma_metric", "dma_status", "sensor_feed", "pressure_event", "work_order", "critical_site",
               "landmark", "dma_geom", "holdout"}

# Bangladeshi mobiles (01XXXXXXXXX, +8801XXXXXXXXX, with optional - or space) and any "+"-prefixed
# international number. Deliberately does NOT match dates like 2025-12-02 or plain IDs.
_PHONE = re.compile(r"(?<![\w+])(?:\+?880[-\s]?|0)1[3-9]\d{2}[-\s]?\d{6}(?!\d)|\+\d[\d\s-]{7,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def redact(text: str) -> str:
    """Mask phone numbers and e-mail addresses (PII must never reach logs or reject rows)."""
    return _EMAIL.sub("[redacted]", _PHONE.sub("[redacted]", text))


@dataclass
class Validated:
    valid: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    rejects: list[tuple[str, RejectRow, dict[str, Any]]] = field(default_factory=list)  # (table, reject, record)


def is_datetime(v: Any) -> bool:
    if not isinstance(v, str) or "T" not in v:
        return False
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


@lru_cache(maxsize=32)
def _validator(schema_dir: str, schema_name: str, path: tuple[str, ...] | None) -> tuple[Draft202012Validator, frozenset[str], frozenset[str]]:
    info: SchemaInfo = load_schemas(schema_dir)[schema_name]
    sub = info.schema
    for key in path or ():
        sub = sub[key]
    return Draft202012Validator(sub), frozenset(sub.get("required", [])), frozenset((sub.get("properties") or {}).keys())


def _reject(row: int, fld: str | None, reason: str, message: str) -> RejectRow:
    return RejectRow(row_no=row, field=fld, reason=reason, message=message)


def check_record(table: str, rec: dict[str, Any], known_dmas: set[str], schema_dir: str) -> RejectRow | None:
    """Return the first reject for one record, or None if it is valid."""
    row = rec.get("_row", 1)
    if table in TABLE_SCHEMA:
        schema_name, path, renames = TABLE_SCHEMA[table]
        validator, required, props = _validator(schema_dir, schema_name, path)
        doc = {renames.get(k, k): v for k, v in rec.items() if not k.startswith("_")}
        # 1. required
        for f in sorted(required):
            if doc.get(f) in (None, "", []):
                return _reject(row, f, f"missing_required:{f}", f"required field '{f}' is empty")
        # 2. numbers
        for f in sorted(NUMERIC_FIELDS & set(doc)):
            v = doc[f]
            if isinstance(v, str):
                return _reject(row, f, "not_numeric", f"'{f}' is not a number: {redact(v)[:40]!r}")
        # 3. timestamps
        for f in sorted(DATETIME_FIELDS & set(doc)):
            if doc[f] is not None and not is_datetime(doc[f]):
                return _reject(row, f, "invalid_timestamp", f"'{f}' is not an ISO-8601 UTC timestamp: {str(doc[f])[:40]!r}")
        # 4. flags
        fl = doc.get("data_quality_flags")
        if isinstance(fl, list):
            bad = [x for x in fl if x not in FLAG_ENUM]
            if bad:
                return _reject(row, "data_quality_flags", "unknown_flag", f"unknown data_quality_flags: {', '.join(bad)}")
        # 5. the Data_Pack JSON schema (drop None for optional fields; schemas type them strictly)
        clean_doc = {k: v for k, v in doc.items() if v is not None and k in props}
        errors = sorted(validator.iter_errors(clean_doc), key=lambda e: list(e.path))
        if errors:
            e = errors[0]
            fld = str(e.path[0]) if e.path else (e.validator_value[0] if e.validator == "required" else None)
            return _reject(row, fld, f"schema:{fld}:{e.validator}", redact(e.message)[:200])
    elif table in ("dma_geom", "holdout"):
        if not rec.get("dma_id"):
            return _reject(row, "dma_id", "missing_required:dma_id", "required field 'dma_id' is empty")
        if table == "dma_geom" and not rec.get("geom_json"):
            return _reject(row, "geometry", "missing_required:geometry", "feature has no geometry")
        if table == "holdout" and isinstance(rec.get("night_flow_kl_h"), str):
            return _reject(row, "night_flow_kl_h", "not_numeric", "'night_flow_kl_h' is not a number")
    # 6. referential check against the DMA master list
    if table in DMA_CHECKED and rec.get("dma_id") and rec["dma_id"] not in known_dmas:
        return _reject(row, "dma_id", "unknown_dma", f"DMA '{rec['dma_id']}' is not in the master list")
    return None


def validate(records: dict[str, list[dict[str, Any]]], known_dmas: set[str], schema_dir: str) -> Validated:
    """Split normalized records into valid ones and rejects (one reject per bad row)."""
    out = Validated()
    bad_metric_rows: set[int] = set()
    for table, recs in records.items():
        if table in ("metrics_eval", "system_state"):
            continue  # follow their parent records (below)
        for rec in recs:
            rej = check_record(table, rec, known_dmas, schema_dir)
            if rej:
                out.rejects.append((table, rej, rec))
                if table == "dma_metric":
                    bad_metric_rows.add(rec["_row"])
            else:
                out.valid.setdefault(table, []).append(rec)
    # A ground-truth tag is kept only if its metric row is valid.
    evals = [r for r in records.get("metrics_eval", []) if r["_row"] not in bad_metric_rows]
    if evals:
        out.valid["metrics_eval"] = evals
    if records.get("system_state"):
        out.valid["system_state"] = records["system_state"]
    return out
