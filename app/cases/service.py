"""Case service: seed, auto-cases, summaries and transitions.

All functions accept an open connection and **never commit**; the caller (a
route or an ingest transaction) owns the transaction.
"""

from __future__ import annotations

from datetime import datetime, timezone
from sqlite3 import Connection

from app.clock import as_of
from app.contracts import ActorRole, AuditRow, CaseState, CaseSummary, QueueSnapshot, ResolutionCode
from app.logging import get_logger
from app.cases.states import validate_transition

log = get_logger("app.cases")


def _utc(conn: Connection) -> str:
    return as_of(conn).isoformat().replace("+00:00", "Z")


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _audit(
    conn: Connection,
    case_id: str,
    ts: str,
    actor: str,
    actor_role: str,
    from_state: str | None,
    to_state: str,
    note: str | None,
    resolution_code: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO case_audit(case_id, ts, actor, actor_role, from_state, to_state, "
        "note, resolution_code, snapshot_version) VALUES(?,?,?,?,?,?,?,?,?)",
        (case_id, ts, actor, actor_role, from_state, to_state, note, resolution_code, None),
    )
    log.info(
        f"{case_id}: {from_state or 'opened'} → {to_state} by {actor_role}"
        + (f" ({resolution_code})" if resolution_code else ""),
        extra={"event": "case.transition", "case_id": case_id, "actor_role": actor_role},
    )
    if from_state is not None:
        try:
            from app.metrics import case_transitions_total
            case_transitions_total.labels(to=to_state).inc()
        except ImportError:  # pragma: no cover
            pass
    return int(cur.lastrowid)


def seed_cases(conn: Connection) -> int:
    """Create CASE-<wo_id> for every open work order. Idempotent."""
    ts = _utc(conn)
    created = 0
    rows = conn.execute(
        "SELECT wo_id, dma_id, opened_at, status, assignee_role FROM work_order "
        "WHERE status != 'closed'"
    ).fetchall()
    mapping = {"open": "new", "assigned": "assigned", "in_progress": "in_progress",
               "escalated": "escalated"}
    for row in rows:
        case_id = f"CASE-{row['wo_id']}"
        state = mapping.get(row["status"], "new")
        owner = row["assignee_role"] or "control_room"
        cur = conn.execute(
            "INSERT OR IGNORE INTO cases(case_id, dma_id, wo_id, state, owner, assignee, "
            "next_step, opened_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (case_id, row["dma_id"], row["wo_id"], state, owner, None, None,
             row["opened_at"], ts),
        )
        if cur.rowcount:
            created += 1
            _audit(conn, case_id, ts, "system", "system", None, state,
                   "seed case from work order")
    return created


def ensure_auto_cases(conn: Connection, snapshot: QueueSnapshot) -> list[str]:
    """At most one open case per DMA for DMAs in the top 3."""
    ts = _utc(conn)
    created: list[str] = []
    for item in snapshot.items[:3]:
        open_case = conn.execute(
            "SELECT case_id FROM cases WHERE dma_id = ? "
            "AND state NOT IN ('resolved', 'closed')",
            (item.dma_id,),
        ).fetchone()
        if open_case:
            _fill_next_step(conn, item, open_case["case_id"])
            continue
        count = conn.execute(
            "SELECT COUNT(*) FROM cases WHERE case_id LIKE ?",
            (f"CASE-{item.dma_id}-%",),
        ).fetchone()[0]
        case_id = f"CASE-{item.dma_id}-{count + 1}"
        conn.execute(
            "INSERT INTO cases(case_id, dma_id, wo_id, state, owner, assignee, next_step, "
            "opened_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (case_id, item.dma_id, None, "new", "control_room", None, item.next_step, ts, ts),
        )
        _audit(conn, case_id, ts, "system", "system", None, "new", "auto-case from top 3")
        created.append(case_id)
    return created


def _fill_next_step(conn: Connection, item, case_id: str) -> None:
    """Copy the engine's recommended next step onto a case that has none.

    A case seeded from a work order starts with ``next_step = NULL``, so the coordinator
    would see an empty card. The step comes from the fusion policy, so it is copied over —
    but **only when the case has no step of its own**: a step a human wrote (a transition
    note) is never overwritten, and a closed case is never touched.
    """
    step = item.next_step
    if not step or step.startswith("No unusual pattern"):
        return
    conn.execute(
        "UPDATE cases SET next_step = ? WHERE case_id = ? AND next_step IS NULL "
        "AND state NOT IN ('resolved', 'closed')",
        (step, case_id),
    )


def case_summary(conn: Connection, dma_id: str) -> CaseSummary | None:
    """Return the open case for a DMA, or its most recently updated case."""
    row = conn.execute(
        "SELECT * FROM cases WHERE dma_id = ? "
        "ORDER BY (state IN ('resolved','closed')), updated_at DESC LIMIT 1",
        (dma_id,),
    ).fetchone()
    if not row:
        return None
    return CaseSummary(
        case_id=row["case_id"], dma_id=row["dma_id"], wo_id=row["wo_id"],
        state=row["state"], owner=row["owner"], assignee=row["assignee"],
        next_step=row["next_step"], opened_at=_parse(row["opened_at"]),
        updated_at=_parse(row["updated_at"]),
    )


def transition(
    conn: Connection,
    case_id: str,
    *,
    to: CaseState,
    actor: str,
    actor_role: ActorRole,
    note: str | None = None,
    resolution_code: ResolutionCode | None = None,
    assignee: str | None = None,
) -> AuditRow:
    """Apply one validated transition and write its audit row; no commit."""
    row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        raise ValueError(f"unknown case: {case_id}")
    from_state: CaseState = row["state"]
    validate_transition(from_state, to, actor_role, resolution_code)
    ts = _utc(conn)
    next_step = None if to in ("resolved", "closed") else (note or row["next_step"])
    conn.execute(
        "UPDATE cases SET state = ?, updated_at = ?, next_step = ?, assignee = ? "
        "WHERE case_id = ?",
        (to, ts, next_step, assignee or row["assignee"], case_id),
    )
    audit_id = _audit(conn, case_id, ts, actor, actor_role, from_state, to, note,
                      resolution_code)
    return AuditRow(
        id=audit_id, case_id=case_id, ts=_parse(ts), actor=actor,
        actor_role=actor_role, from_state=from_state, to_state=to, note=note,
        resolution_code=resolution_code,
    )
