"""Simulated clock routes (B-11, ARCHITECTURE.md §3.2).

`GET /api/v1/clock` reads `as_of`; `POST /api/v1/clock` moves it forward only
(409 otherwise) and recomputes. Only `reset` takes the clock back.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app import clock, runtime
from app.logging import get_logger

router = APIRouter()
log = get_logger("app.clock")


class ClockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: AwareDatetime


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@router.get("/clock")
def get_clock() -> dict:
    return {"as_of": _iso(clock.as_of()), "default": _iso(clock.default())}


@router.post("/clock")
async def set_clock(body: ClockRequest) -> dict:
    before = clock.as_of()
    target = body.as_of.astimezone(timezone.utc)
    if target < before:
        raise HTTPException(status_code=409,
                            detail=f"clock only moves forward (now {_iso(before)})")
    changed = clock.advance_to(target)
    if changed:
        log.info(f"clock advanced {_iso(before)} -> {_iso(target)}",
                 extra={"event": "clock.advanced", "as_of": _iso(target)})
        await run_in_threadpool(runtime.recompute, "clock")
    return {"as_of": _iso(clock.as_of()), "changed": changed, "previous": _iso(before)}
