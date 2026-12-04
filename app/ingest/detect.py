"""Entity detection for ingest files (ARCHITECTURE.md §5.1; TASKS.md A-04).

The entity is detected from the file's **shape**, never from its name:

- GeoJSON FeatureCollection            → ``dma_boundaries``
- CSV header / JSON keys               → the schema in ``Data_Pack/schemas`` whose
                                          ``required`` fields are all present; if several
                                          match, the one sharing the most properties wins
- CSV with ``notes_for_team_validation`` and only part of a metric record
                                        → ``holdout_injection`` (optional self-test, never
                                          production data; PLAN.md / A-24)

Scenario overlays need no special case: ``dma_metrics_overlay.csv`` and
``dma_metrics_normalize.csv`` have the ``dma_metrics`` header, and
``citizen_reports_burst.csv`` has the ``citizen_reports`` header.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.ingest.loaders import Loaded, data_pack_dir

# Entities that are not a Data_Pack schema.
DMA_BOUNDARIES = "dma_boundaries"
HOLDOUT = "holdout_injection"


@dataclass(frozen=True)
class SchemaInfo:
    name: str  # e.g. "dma_metrics" (file stem without ".schema")
    required: frozenset[str]
    properties: frozenset[str]
    schema: dict


@lru_cache(maxsize=4)
def load_schemas(schema_dir: str | None = None) -> dict[str, SchemaInfo]:
    """Read every ``*.schema.json`` (cached per directory)."""
    d = Path(schema_dir) if schema_dir else data_pack_dir() / "schemas"
    out: dict[str, SchemaInfo] = {}
    for f in sorted(d.glob("*.schema.json")):
        schema = json.loads(f.read_text(encoding="utf-8"))
        name = f.name.removesuffix(".schema.json")
        out[name] = SchemaInfo(
            name=name,
            required=frozenset(schema.get("required", [])),
            properties=frozenset((schema.get("properties") or {}).keys()),
            schema=schema,
        )
    if not out:
        raise FileNotFoundError(f"no *.schema.json files in {d}")
    return out


def detect_entity(loaded: Loaded, schemas: dict[str, SchemaInfo] | None = None) -> str | None:
    """Return the entity name for a loaded file, or None if it matches nothing."""
    if loaded.kind == "geojson":
        return DMA_BOUNDARIES
    schemas = schemas or load_schemas()
    keys = {k.strip() for k in loaded.keys if k}
    candidates = [s for s in schemas.values() if s.required and s.required <= keys]
    if candidates:
        best = max(candidates, key=lambda s: (len(s.properties & keys), len(s.required)))
        return best.name
    if "notes_for_team_validation" in keys and {"dma_id", "ts", "night_flow_kl_h"} <= keys:
        return HOLDOUT
    return None


def describe_mismatch(loaded: Loaded, schemas: dict[str, SchemaInfo] | None = None) -> str:
    """Human message for an undetected file: the closest schema and what it is missing."""
    schemas = schemas or load_schemas()
    keys = {k.strip() for k in loaded.keys if k}
    closest = max(schemas.values(), key=lambda s: len(s.required & keys))
    missing = sorted(closest.required - keys)
    if not closest.required & keys:
        return "file type not recognized: its columns/keys match no Data_Pack schema"
    return f"file type not recognized: closest is '{closest.name}', missing {', '.join(missing)}"
