"""Runtime configuration from the environment (ARCHITECTURE.md §14.1).

No secrets are hard-coded: `.env` is loaded by Docker Compose into the process
environment, and only `.env.example` is committed.
"""

from __future__ import annotations

import os
from pathlib import Path


def _get(name: str, default: str | None = None) -> str | None:
    return os.getenv(name, default)


APP_BIND = _get("APP_BIND", "127.0.0.1") or "127.0.0.1"
APP_PORT = int(_get("APP_PORT", "8000") or "8000")
AS_OF_RAW = _get("AS_OF", "2025-12-01T18:00:00Z") or "2025-12-01T18:00:00Z"
SEED_ON_START = (_get("SEED_ON_START", "true") or "true").lower() in {"1", "true", "yes"}
LOG_LEVEL = (_get("LOG_LEVEL", "INFO") or "INFO").upper()
ADMIN_TOKEN = _get("ADMIN_TOKEN")
GRAFANA_ADMIN_PASSWORD = _get("GRAFANA_ADMIN_PASSWORD")
DATA_PACK_DIR = Path(_get("DATA_PACK_DIR", "/data_pack") or "/data_pack")
DB_PATH = _get("DB_PATH", "/var/lib/neurahack/neurahack.db") or "/var/lib/neurahack/neurahack.db"
STALE_AFTER_MIN = _get("STALE_AFTER_MIN")
APP_URL = _get("APP_URL", "http://127.0.0.1:8000") or "http://127.0.0.1:8000"
ENGINE_FIXTURE = _get("ENGINE_FIXTURE")


def admin_token() -> str | None:
    """The admin token as currently set (read per call; empty means unset)."""
    return os.getenv("ADMIN_TOKEN") or None


def admin_token_state() -> str:
    """`disabled` (unset), `insecure` (the example value) or `ok` (ARCHITECTURE.md §7)."""
    token = admin_token()
    if token is None:
        return "disabled"
    return "insecure" if token == "change-me" else "ok"
