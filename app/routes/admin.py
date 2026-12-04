"""Admin failure toggles, restore and reset (B-10, ARCHITECTURE.md §7).

Every path needs `X-Admin-Token` equal to env `ADMIN_TOKEN`:
- unset/empty token → 503 "admin disabled: set ADMIN_TOKEN" (no silent default);
- wrong or missing header → 401.
Toggles live in `app.state` (in memory: a restart is the safe default); the
engine reads them at recompute, so each change triggers one.
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.concurrency import run_in_threadpool

from app import config, runtime, state
from app.clock import as_of
from app.logging import get_logger

router = APIRouter(prefix="/admin")
log = get_logger("app.admin")


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    expected = config.admin_token()
    if expected is None:
        raise HTTPException(status_code=503, detail="admin disabled: set ADMIN_TOKEN")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="invalid or missing X-Admin-Token")


def _status(action: str) -> dict:
    snap = runtime.snapshot()
    return {
        "action": action,
        # The toggles the published snapshot was computed with, so the mode and the
        # toggles in this response always describe the same generation.
        "toggles": snap.toggles if snap else state.disabled_targets(),
        "mode": snap.mode if snap else None,
        "snapshot_version": snap.snapshot_version if snap else None,
        "as_of": as_of().isoformat().replace("+00:00", "Z"),
    }


@router.post("/fail/{target}", dependencies=[Depends(require_admin)])
async def fail(target: str) -> dict:
    if not state.disable(target):
        raise HTTPException(status_code=404, detail=f"unknown target: {target}")
    log.warning(f"admin disabled {target}", extra={"event": "admin.toggle"})
    await run_in_threadpool(runtime.recompute, f"admin:fail:{target}")
    return _status(f"fail:{target}")


@router.post("/restore", dependencies=[Depends(require_admin)])
async def restore() -> dict:
    state.restore()
    log.info("admin restored all toggles", extra={"event": "admin.toggle"})
    await run_in_threadpool(runtime.recompute, "admin:restore")
    return _status("restore")


@router.post("/reset", dependencies=[Depends(require_admin)])
async def reset() -> dict:
    done = await run_in_threadpool(runtime.reset)
    if not done:
        raise HTTPException(status_code=503, detail="reset unavailable: seed module not deployed")
    log.info("admin reset to the seeded baseline", extra={"event": "admin.toggle"})
    return _status("reset")
