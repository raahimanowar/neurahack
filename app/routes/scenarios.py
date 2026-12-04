"""Scenario replays (B-11, ARCHITECTURE.md §3.5, §10).

`POST /api/v1/scenarios/{a..e}/replay` applies a scenario through A-21's
idempotent `replay()` (additive, advances the clock to the scenario time), then
recomputes. Re-applying reports `unchanged` and adds no audit rows.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from app import runtime

router = APIRouter()
SCENARIOS = ("a", "b", "c", "d", "e")


@router.post("/scenarios/{scenario_id}/replay")
async def replay(scenario_id: str) -> dict:
    sid = scenario_id.lower()
    if sid not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"unknown scenario: {scenario_id}")
    result = await run_in_threadpool(runtime.replay, sid)
    if result is None:
        raise HTTPException(status_code=503, detail="scenario replay unavailable: not deployed yet")
    payload = result.model_dump(mode="json")
    payload["ok"] = result.ok  # a property, so model_dump leaves it out
    snap = runtime.snapshot()
    payload["snapshot_version"] = snap.snapshot_version if snap else None
    return payload
