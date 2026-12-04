"""Case list/get/transition and audit export (B-09)."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app import runtime
from app.cases.service import transition
from app.contracts import AuditRow, CaseSummary, TransitionRequest
from app.db import conn as db

router = APIRouter()


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _summary(row) -> CaseSummary:
    return CaseSummary(
        case_id=row["case_id"], dma_id=row["dma_id"], wo_id=row["wo_id"],
        state=row["state"], owner=row["owner"], assignee=row["assignee"],
        next_step=row["next_step"], opened_at=_utc(row["opened_at"]),
        updated_at=_utc(row["updated_at"]),
    )


def _audit(row) -> AuditRow:
    return AuditRow(
        id=row["id"], case_id=row["case_id"], ts=_utc(row["ts"]),
        actor=row["actor"], actor_role=row["actor_role"],
        from_state=row["from_state"], to_state=row["to_state"], note=row["note"],
        resolution_code=row["resolution_code"], snapshot_version=row["snapshot_version"],
    )


def _get_case(conn, case_id: str):
    row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown case")
    return row


@router.get("/cases")
def list_cases() -> list[dict]:
    own = db.connect()
    try:
        rows = own.execute("SELECT * FROM cases ORDER BY updated_at DESC").fetchall()
        return [_summary(row).model_dump(mode="json") for row in rows]
    finally:
        own.close()


@router.get("/cases/{case_id}")
def get_case(case_id: str) -> dict:
    own = db.connect()
    try:
        return _summary(_get_case(own, case_id)).model_dump(mode="json")
    finally:
        own.close()


@router.post("/cases/{case_id}/transition")
def transition_case(case_id: str, body: TransitionRequest) -> dict:
    own = db.connect()
    try:
        _get_case(own, case_id)
        audit = transition(
            own, case_id, to=body.to, actor=body.actor, actor_role=body.actor_role,
            note=body.note, resolution_code=body.resolution_code, assignee=body.assignee,
        )
    except ValueError as exc:
        message = str(exc)
        status = 403 if "cannot move" in message or "cannot use resolution code" in message else 409
        raise HTTPException(status_code=status, detail=message) from exc
    finally:
        own.close()
    runtime.recompute("case_transition")  # case summaries live in the precomputed detail
    return audit.model_dump(mode="json")


@router.get("/cases/{case_id}/audit")
def case_audit(case_id: str) -> list[dict]:
    own = db.connect()
    try:
        _get_case(own, case_id)
        rows = own.execute(
            "SELECT * FROM case_audit WHERE case_id = ? ORDER BY id", (case_id,)
        ).fetchall()
        return [_audit(row).model_dump(mode="json") for row in rows]
    finally:
        own.close()


@router.get("/cases/{case_id}/audit.csv")
def case_audit_csv(case_id: str) -> Response:
    own = db.connect()
    try:
        _get_case(own, case_id)
        rows = own.execute(
            "SELECT * FROM case_audit WHERE case_id = ? ORDER BY id", (case_id,)
        ).fetchall()
    finally:
        own.close()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "case_id", "ts", "actor", "actor_role", "from_state",
                     "to_state", "note", "resolution_code", "snapshot_version"])
    for row in rows:
        writer.writerow([row["id"], row["case_id"], row["ts"], row["actor"],
                         row["actor_role"], row["from_state"] or "", row["to_state"],
                         row["note"] or "", row["resolution_code"] or "",
                         row["snapshot_version"] or ""])
    return Response(buffer.getvalue(), media_type="text/csv")
