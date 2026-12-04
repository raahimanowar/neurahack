"""GET /api/v1/system — feeds, roles, mode, versions and crew capacity (B-06)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app import config, state
from app.clock import as_of
from app.contracts import CrewCapacity, FeedState, SystemStatus
from app.db import conn as db
from app.routes.queue import current_snapshot

router = APIRouter()


def _utc(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@router.get("/system")
def system_status() -> dict:
    snapshot = current_snapshot()
    own = db.connect()
    try:
        seeded = own.execute("SELECT COUNT(*) FROM dma").fetchone()[0] > 0
        feeds = [
            FeedState(
                sensor_id=row["sensor_id"], dma_id=row["dma_id"],
                feed_status=row["feed_status"], last_live_at=_utc(row["last_live_at"]),
            )
            for row in own.execute("SELECT * FROM sensor_feed ORDER BY sensor_id").fetchall()
        ]
        items = snapshot.items if snapshot else []
        crews = [
            CrewCapacity(
                crew_id=row["crew_id"], crew_type=row["crew_type"],
                status=row["status"], max_jobs_per_shift=row["max_jobs_per_shift"],
                suggested_jobs=sum(1 for item in items if item.suggested_crew == row["crew_id"]),
            )
            for row in own.execute("SELECT * FROM crew ORDER BY crew_id").fetchall()
        ]
    finally:
        own.close()
    status = SystemStatus(
        as_of=as_of(),
        mode=snapshot.mode if snapshot else "normal",
        seeded=seeded,
        snapshot_version=snapshot.snapshot_version if snapshot else None,
        policy_version=snapshot.policy_version if snapshot else None,
        model_versions=snapshot.model_versions if snapshot else {},
        roles=snapshot.roles if snapshot else {},
        feeds=feeds,
        crews=crews,
        toggles=snapshot.toggles if snapshot else state.disabled_targets(),
        admin_token=config.admin_token_state(),
    )
    return status.model_dump(mode="json")


def loadtest_path() -> Path:
    """Where `loadtest/run.py` writes its summary (env LOADTEST_RESULTS overrides)."""
    default = Path(__file__).resolve().parents[2] / "loadtest" / "results" / "results.json"
    return Path(os.getenv("LOADTEST_RESULTS", str(default)))


@router.get("/system/loadtest")
def loadtest_summary() -> dict:
    """Latest load-test summary for the Ops page (DESIGN.md §5.3); read-only."""
    path = loadtest_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no load-test results yet: run make loadtest")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="load-test results are unreadable") from exc
