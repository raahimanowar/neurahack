"""GET /health — liveness + readiness (ARCHITECTURE.md §10)."""

from __future__ import annotations

from contextlib import closing

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import config, state
from app.clock import as_of, default as default_as_of
from app.db import conn as db
from app.routes.queue import current_snapshot

router = APIRouter()


def _admin_token_state() -> str:
    if config.ADMIN_TOKEN is None:
        return "disabled"
    return "insecure" if config.ADMIN_TOKEN == "change-me" else "ok"


def health_payload() -> dict:
    """Build the health document; the caller decides the HTTP status."""
    snapshot = current_snapshot()
    try:
        own = db.connect()
        try:
            own.execute("SELECT 1").fetchone()
            seeded = own.execute("SELECT COUNT(*) FROM dma").fetchone()[0] > 0
        finally:
            own.close()
        db_ok = True
    except Exception:
        db_ok = False
        seeded = False

    try:
        clock_value = as_of()
    except Exception:
        clock_value = default_as_of()  # wall-clock-free fallback for a degraded DB
    roles = dict(snapshot.roles) if snapshot else {
        role: "unavailable" for role in ("temporal", "hydraulic", "reports", "impact")
    }
    degraded = any(value != "ok" for value in roles.values())
    status = "degraded" if degraded else "ready"
    return {
        "status": status,
        "db": "ok" if db_ok else "error",
        "seeded": seeded,
        "as_of": clock_value.isoformat().replace("+00:00", "Z"),
        "roles": roles,
        "mode": snapshot.mode if snapshot else "none",
        "snapshot_version": snapshot.snapshot_version if snapshot else None,
        "policy_version": snapshot.policy_version if snapshot else None,
        "model_versions": snapshot.model_versions if snapshot else {},
        "admin_token": _admin_token_state(),
        "toggles": state.disabled_targets(),
    }


@router.get("/health")
def health() -> object:
    payload = health_payload()
    ready = payload["db"] == "ok" and payload["snapshot_version"] is not None
    if not ready:
        payload["status"] = "starting"
        return JSONResponse(status_code=503, content=payload)
    return payload  # role failures stay 200 with status "degraded"
