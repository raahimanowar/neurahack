"""File loaders for ingest (ARCHITECTURE.md §5.1).

Each loader turns one file into a :class:`Loaded` value: the raw "shape" used for
entity detection (CSV headers, JSON keys or GeoJSON) and a list of row dicts.
Values stay raw (CSV values are strings); normalization happens in A-06.

Row numbers are **data** row numbers starting at 1 (header excluded), matching
``RejectRow.row_no`` in the contracts.
"""

from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[2]

FileKind = Literal["csv", "json_object", "json_list", "geojson"]


class LoadError(Exception):
    """The file can't be read or parsed (bad encoding, bad JSON, unsupported type)."""


@dataclass
class Loaded:
    kind: FileKind
    keys: list[str]  # CSV header, or top-level JSON keys / keys of the first list item
    rows: list[dict[str, Any]]
    raw: Any = None  # parsed JSON (object files keep their full structure here)
    warnings: list[str] = field(default_factory=list)


def data_pack_dir() -> Path:
    """Data_Pack root: env ``DATA_PACK_DIR`` (``/data_pack`` in Docker), else the repo copy."""
    return Path(os.environ.get("DATA_PACK_DIR", REPO_ROOT / "Data_Pack" / "Data_Pack"))


def _read_text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig")  # tolerate a BOM
    except UnicodeDecodeError as e:
        raise LoadError(f"not UTF-8 text ({e.reason} at byte {e.start})") from e
    except OSError as e:
        raise LoadError(f"cannot read file: {e.strerror}") from e


def load_csv(path: Path) -> Loaded:
    text = _read_text(path)
    if not text.strip():
        raise LoadError("empty file")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [h.strip() for h in (reader.fieldnames or []) if h is not None]
    if not header or all(not h for h in header):
        raise LoadError("no CSV header")
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, row in enumerate(reader, start=1):
        extra = row.pop(None, None)  # more cells than headers
        if extra:
            warnings.append(f"row {i}: {len(extra)} extra cell(s) ignored")
        rows.append({(k or "").strip(): v for k, v in row.items()})
    return Loaded("csv", header, rows, warnings=warnings)


def load_json(path: Path) -> Loaded:
    text = _read_text(path)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LoadError(f"invalid JSON at line {e.lineno} column {e.colno}: {e.msg}") from e
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        return _geojson_rows(data)
    if isinstance(data, dict):
        return Loaded("json_object", list(data.keys()), [data], raw=data)
    if isinstance(data, list):
        if not all(isinstance(x, dict) for x in data):
            raise LoadError("JSON list must contain objects")
        keys = list(data[0].keys()) if data else []
        return Loaded("json_list", keys, list(data), raw=data)
    raise LoadError("JSON must be an object or a list of objects")


def _geojson_rows(fc: dict) -> Loaded:
    rows, warnings = [], []
    for i, feat in enumerate(fc.get("features") or [], start=1):
        props = (feat or {}).get("properties") or {}
        geom = (feat or {}).get("geometry")
        if not props.get("dma_id") or not geom:
            warnings.append(f"feature {i}: missing properties.dma_id or geometry")
        rows.append({"dma_id": props.get("dma_id"), "name": props.get("name"), "geometry": geom})
    return Loaded("geojson", ["type", "features"], rows, raw=fc, warnings=warnings)


def load_file(path: str | os.PathLike) -> Loaded:
    """Load a CSV, JSON or GeoJSON file by extension."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".csv":
        return load_csv(p)
    if ext in (".json", ".geojson"):
        return load_json(p)
    raise LoadError(f"unsupported file type '{ext or '(none)'}'; expected .csv, .json or .geojson")
