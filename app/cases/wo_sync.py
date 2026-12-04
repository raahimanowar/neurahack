"""Work-order → case synchronisation (ARCHITECTURE.md §8.2).

Scenario E merges a `work_order_update` payload into the existing work order.
This runs inside the ingest transaction: it preserves `assignee_role`, writes
the audit row through the case service, and never commits.
"""

from __future__ import annotations

from datetime import datetime
from sqlite3 import Connection

from app.cases.service import _audit, _utc
from app.contracts import AuditRow

_STATE = {
    "open": "new",
    "assigned": "assigned",
    "in_progress": "in_progress",
    "escalated": "escalated",
    "closed": "closed",
}


def sync_work_order(conn: Connection, wo_id: str, update: dict) -> AuditRow | None:
    """Merge an update by wo_id; return an AuditRow, or None when idempotent."""
    wo = conn.execute("SELECT * FROM work_order WHERE wo_id = ?", (wo_id,)).fetchone()
    if not wo:
        return None
    status = update.get("status", wo["status"])
    closed_at = update.get("closed_at", wo["closed_at"])
    resolution_code = update.get("resolution_code", wo["resolution_code"])
    notes = update.get("notes", wo["notes"])
    to_state = _STATE[status]

    case = conn.execute(
        "SELECT * FROM cases WHERE case_id = ?", (f"CASE-{wo_id}",)
    ).fetchone()
    if case is not None:
        already = conn.execute(
            "SELECT id FROM case_audit WHERE case_id = ? AND to_state = ? "
            "AND resolution_code IS ? AND note IS ? AND actor = 'system:wo_sync'",
            (case["case_id"], to_state, resolution_code, notes),
        ).fetchone()
        if already and wo["status"] == status:
            return None  # re-replay: no second audit row

    conn.execute(
        "UPDATE work_order SET status = ?, closed_at = ?, resolution_code = ?, notes = ? "
        "WHERE wo_id = ?",
        (status, closed_at, resolution_code, notes, wo_id),
    )
    if case is None:
        return None
    from_state = case["state"]
    if from_state == to_state:
        return None
    ts = _utc(conn)
    conn.execute(
        "UPDATE cases SET state = ?, updated_at = ?, next_step = ?, assignee = assignee "
        "WHERE case_id = ?",
        (to_state, ts, None, case["case_id"]),
    )
    audit_id = _audit(conn, case["case_id"], ts, "system:wo_sync", "system",
                      from_state, to_state, notes, resolution_code)
    return AuditRow(
        id=audit_id, case_id=case["case_id"],
        ts=datetime.fromisoformat(ts.replace("Z", "+00:00")),
        actor="system:wo_sync", actor_role="system", from_state=from_state,
        to_state=to_state, note=notes, resolution_code=resolution_code,
    )
