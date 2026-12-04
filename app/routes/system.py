"""GET /api/v1/system — feeds, roles, mode, versions and crew capacity (B-06)."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter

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


def _admin_token_state() -> str:
    if config.ADMIN_TOKEN is None:
        return "disabled"
    return "insecure" if config.ADMIN_TOKEN == "change-me" else "ok"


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
        crews = [
            CrewCapacity(
                crew_id=row["crew_id"], crew_type=row["crew_type"],
                status=row["status"], max_jobs_per_shift=row["max_jobs_per_shift"],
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
        toggles=state.disabled_targets(),
        admin_token=_admin_token_state(),
    )
    return status.model_dump(mode="json")
