"""Multi-shift crew scheduling sketch (brief §6 Optional; suggestion-only).

Projects the live ranked queue (plus unranked items requiring desk/meter audit) onto
24-hour shift windows derived from ``crews.csv``:

1. **Current shift**: crews currently ``available`` and covering ``as_of`` (matches
   ``app/fusion/crews.py`` capacity and specialty constraints), plus visibility of
   on-shift ``busy`` crews.
2. **Next shift**: incoming crews whose next shift window follows ``as_of`` (e.g.
   day-shift acoustic, pressure-survey, and meter-audit teams taking overflow jobs
   once ``CREW-N1`` reaches ``2/2``).
3. **Unscheduled overflow**: any actionable item that still has no matching slot in
   the next 24 h.

Hard boundary: every slot is a **suggestion only**. There is no ``auto_dispatch``
flag anywhere; a human coordinator assigns every job through the case workflow.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from app.contracts import FusedAssessment, QueueSnapshot
from app.fusion.crews import crew_type_for, on_shift
from app.obs.view import parse_ts

SLOT_DURATION_MIN: dict[str, int] = {
    "acoustic_survey": 120,
    "pressure_survey": 120,
    "meter_audit": 90,
    "excavation_repair": 180,
}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_shift_window(crew: dict, as_of: datetime) -> tuple[datetime, datetime]:
    """Project a crew's repeating daily shift window forward to the next shift after ``as_of``."""
    start = parse_ts(crew["shift_start"])
    end = parse_ts(crew["shift_end"])
    duration = end - start
    if duration <= timedelta(0):
        duration = timedelta(hours=10)
    while start <= as_of:
        start += timedelta(days=1)
    return start, start + duration


def _schedule_window(
    pending: list[tuple[FusedAssessment, str]],
    crews: list[tuple[dict, datetime, datetime]],
    start_floor: datetime,
) -> tuple[list[dict], list[tuple[FusedAssessment, str]]]:
    """Greedy specialty- and capacity-respecting slot allocation within one shift window."""
    slots: list[dict] = []
    remaining: list[tuple[FusedAssessment, str]] = []
    cursor: dict[str, datetime] = {c["crew_id"]: max(start_floor, s) for c, s, _ in crews}
    used: dict[str, int] = {c["crew_id"]: 0 for c, _, _ in crews}

    for item, need in pending:
        dur = timedelta(minutes=SLOT_DURATION_MIN.get(need, 120))
        chosen = None
        for crew, win_start, win_end in crews:
            cid = crew["crew_id"]
            cap = crew.get("max_jobs_per_shift") or 1
            if crew["crew_type"] != need or used[cid] >= cap:
                continue
            slot_start = max(cursor[cid], win_start)
            slot_end = slot_start + dur
            if slot_end > win_end:
                continue
            chosen = (crew, slot_start, slot_end)
            break
        if chosen is None:
            remaining.append((item, need))
            continue
        crew, slot_start, slot_end = chosen
        cid = crew["crew_id"]
        used[cid] += 1
        cursor[cid] = slot_end
        slots.append({
            "crew_id": cid,
            "crew_name": crew["crew_name"],
            "crew_type": crew["crew_type"],
            "shift": crew["shift"],
            "base_zone_code": crew["base_zone_code"],
            "dma_id": item.dma_id,
            "rank": item.rank,
            "priority": item.priority,
            "confidence_label": item.confidence_label,
            "review_required": item.review_required,
            "case_id": item.case_id,
            "next_step": item.next_step,
            "slot_start": _iso(slot_start),
            "slot_end": _iso(slot_end),
            "job_index": used[cid],
            "max_jobs_per_shift": crew.get("max_jobs_per_shift") or 1,
            "status": "suggested",
        })
    return slots, remaining


def build_crew_schedule(conn: sqlite3.Connection, snapshot: QueueSnapshot | None, as_of: datetime) -> dict:
    """Build a 24-hour multi-shift scheduling sketch from the live snapshot and crew roster."""
    crews = [dict(r) for r in conn.execute("SELECT * FROM crew ORDER BY crew_id").fetchall()]
    all_items = ([*snapshot.items, *snapshot.unranked] if snapshot else [])
    actionable: list[tuple[FusedAssessment, str]] = []
    for item in all_items:
        need = crew_type_for(item.next_step)
        if need is not None:
            actionable.append((item, need))

    # 1. Current shift: available crews whose shift covers as_of
    current_usable: list[tuple[dict, datetime, datetime]] = []
    busy_now: list[dict] = []
    for c in crews:
        s, e = parse_ts(c["shift_start"]), parse_ts(c["shift_end"])
        if on_shift(c, as_of):
            current_usable.append((c, s, e))
        elif c["status"] == "busy" and s <= as_of <= e:
            busy_now.append({
                "crew_id": c["crew_id"],
                "crew_name": c["crew_name"],
                "crew_type": c["crew_type"],
                "shift": c["shift"],
                "status": c["status"],
                "shift_start": _iso(s),
                "shift_end": _iso(e),
                "max_jobs_per_shift": c["max_jobs_per_shift"],
            })

    current_slots, after_current = _schedule_window(actionable, current_usable, as_of)

    # 2. Next shift: incoming crews (off-shift now, or next day's cycle for crews already used)
    next_usable: list[tuple[dict, datetime, datetime]] = []
    for c in crews:
        ns, ne = _next_shift_window(c, as_of)
        if ns <= as_of + timedelta(hours=24):
            next_usable.append((c, ns, ne))
    next_usable.sort(key=lambda x: (x[1], x[0]["crew_id"]))
    next_slots, unscheduled = _schedule_window(after_current, next_usable, as_of)

    roster_summary = []
    for c in crews:
        cid = c["crew_id"]
        now_count = sum(1 for sl in current_slots if sl["crew_id"] == cid)
        next_count = sum(1 for sl in next_slots if sl["crew_id"] == cid)
        roster_summary.append({
            "crew_id": cid,
            "crew_name": c["crew_name"],
            "crew_type": c["crew_type"],
            "shift": c["shift"],
            "status": c["status"],
            "base_zone_code": c["base_zone_code"],
            "shift_start": c["shift_start"],
            "shift_end": c["shift_end"],
            "max_jobs_per_shift": c["max_jobs_per_shift"],
            "current_shift_suggested": now_count,
            "next_shift_suggested": next_count,
        })

    return {
        "as_of": _iso(as_of),
        "snapshot_version": snapshot.snapshot_version if snapshot else None,
        "mode": snapshot.mode if snapshot else "normal",
        "horizon_hours": 24,
        "suggestion_only": True,
        "note": "Crew scheduling sketch only — a human assigns every job; no crew is dispatched automatically.",
        "shifts": [
            {
                "id": "current",
                "label": "Current shift",
                "slots": current_slots,
                "busy_crews": busy_now,
            },
            {
                "id": "next",
                "label": "Next shift (next 24 h)",
                "slots": next_slots,
                "busy_crews": [],
            },
        ],
        "unscheduled": [
            {
                "dma_id": item.dma_id,
                "rank": item.rank,
                "crew_type_needed": need,
                "next_step": item.next_step,
                "reason": f"waiting: no matching {need} capacity in next 24 h",
            }
            for item, need in unscheduled
        ],
        "roster": roster_summary,
    }
