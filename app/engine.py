"""Recompute engine and in-memory snapshot (ARCHITECTURE.md §4; PLAN.md §3.1).

    recompute(reason) → observation view (A-11) → registered roles (A-13..A-16)
                     → fusion (A-12 aggregation; F1–F9 in A-17) → ranking → QueueSnapshot

The snapshot (queue + precomputed per-DMA detail) is held in memory for fast reads
(``GET /api/v1/queue`` and ``/dma/{id}`` are the load-test targets) and stored in
``queue_snapshot``. ``recompute`` is synchronous and guarded by a ``threading.Lock``;
routes call it through ``run_in_threadpool``.

Simulated time comes from B-02's ``app.clock.as_of()`` and admin toggles from
``app.state`` unless the caller passes them (tests, the CLI path through the API).
A role that raises, isn't built yet, or is disabled becomes ``unavailable``; the
recompute always finishes. The fallback ranker for ``intel`` disabled is A-19.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from app.contracts import (DmaDetail, FactorView, FusedAssessment, QueueSnapshot, RoleOutput,
                           SeriesPoint)
from app.db.conn import connect, init_db
from app.fusion import config as cfg
from app.fusion.policy import Aggregate, aggregate
from app.fusion.ranker import rank
from app.logging import get_logger
from app.obs.view import DmaObservation, ObservationView, build_view

log = get_logger("app.engine")

_lock = threading.Lock()
_current: QueueSnapshot | None = None
_details: dict[str, DmaDetail] = {}

LABEL_BN = {"high": "উচ্চ", "medium": "মাঝারি", "low": "নিম্ন"}


# ---------------------------------------------------------------- public API (PLAN.md §3.1)
def current() -> QueueSnapshot | None:
    """The last good snapshot (None until the first recompute).

    Dev only (PLAN.md §3.4): with ``ENGINE_FIXTURE=fresh|b|c|fallback`` set, B-04's committed
    fixture is returned instead, so the UI can be built before the real engine has data.
    """
    try:
        from app.fixtures import current as fixture_current  # B-04
    except ImportError:  # pragma: no cover
        fixture_current = None
    if fixture_current is not None and (fixture := fixture_current()) is not None:
        return fixture
    return _current


def dma_detail(dma_id: str) -> DmaDetail | None:
    """Precomputed detail for one DMA from the last snapshot."""
    return _details.get(dma_id)


def recompute(reason: str, *, conn: sqlite3.Connection | None = None, as_of: datetime | None = None,
              disabled: set[str] | frozenset[str] | None = None,
              roles: dict[str, Callable] | None = None) -> QueueSnapshot:
    """Rebuild the queue at the simulated time and publish it (thread-safe)."""
    global _current, _details
    with _lock:
        t0 = time.perf_counter()
        own = conn is None
        if own:
            conn = connect()
            init_db(conn)
        try:
            as_of = as_of or _clock_now(conn)
            disabled = set(disabled) if disabled is not None else _disabled_now()
            roles = roles if roles is not None else _registry()
            log.info(f"recompute started ({reason}) at as_of {_iso(as_of)}",
                     extra={"event": "recompute.started", "as_of": _iso(as_of)})
            view = build_view(conn, as_of)
            outputs, role_state, versions = _run_roles(view, roles, disabled)
            items = [_assess(dma, outputs[dma.dma_id], versions, view) for dma in view.dmas.values()]
            ranked = rank(items)
            version = (conn.execute("SELECT COALESCE(MAX(version), 0) FROM queue_snapshot").fetchone()[0] or 0) + 1
            ms = (time.perf_counter() - t0) * 1000
            snap = QueueSnapshot(
                snapshot_version=version, as_of=as_of, generated_at=datetime.now(UTC), mode="normal",
                policy_version=cfg.POLICY_VERSION, model_versions=versions, roles=role_state,
                items=ranked, unranked=[], recompute_ms=round(ms, 2))
            by_id = {a.dma_id: a for a in ranked}
            details = {d: _detail(conn, view.dmas[d], by_id[d], outputs[d]) for d in view.dmas}
            conn.execute(
                "INSERT INTO queue_snapshot(version, as_of, generated_at, mode, policy_version, payload)"
                " VALUES (?,?,?,?,?,?)",
                (version, _iso(as_of), _iso(snap.generated_at), snap.mode, snap.policy_version,
                 json.dumps({"snapshot": snap.model_dump(mode="json"),
                             "details": {k: v.model_dump(mode="json") for k, v in details.items()}},
                            ensure_ascii=False)))
            _current, _details = snap, details
        finally:
            if own:
                conn.close()
        _observe(snap, ms)
        log.info(f"recompute finished: snapshot {version}, {len(ranked)} ranked, {ms:.1f} ms",
                 extra={"event": "recompute.finished", "snapshot_version": version, "as_of": _iso(as_of)})
        return snap


def reset_memory() -> None:
    """Forget the in-memory snapshot (used by reset and tests)."""
    global _current, _details
    with _lock:
        _current, _details = None, {}


# ---------------------------------------------------------------- integration seams (B-02)
def _clock_now(conn: sqlite3.Connection) -> datetime:
    from app.clock import as_of
    return as_of(conn)  # same connection as the recompute (B-02 accepts an optional conn)


def _disabled_now() -> set[str]:
    from app.state import disabled_targets
    return set(disabled_targets())


def _registry() -> dict[str, Callable]:
    from app.roles import load_all
    return load_all()


def _observe(snap: QueueSnapshot, ms: float) -> None:
    try:
        from app.metrics import queue_mode, recompute_duration_seconds, role_status
    except ImportError:  # pragma: no cover
        return
    recompute_duration_seconds.observe(ms / 1000)
    for role, status in snap.roles.items():
        role_status.labels(role=role).set(0 if status == "unavailable" else 1)
    for mode in ("normal", "fallback"):
        queue_mode.labels(mode=mode).set(1 if snap.mode == mode else 0)


# ---------------------------------------------------------------- internals
def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unavailable(role: str, dma_id: str, why: str) -> RoleOutput:
    return RoleOutput(role=role, dma_id=dma_id, status="unavailable", score=0.0, confidence=0.0,
                      evidence={"reason": why}, version="n/a")


def _run_roles(view: ObservationView, roles: dict[str, Callable], disabled: set[str]):
    """Run each role over the whole view; failures and gaps become ``unavailable``."""
    outputs: dict[str, dict[str, RoleOutput]] = {d: {} for d in view.dmas}
    role_state: dict[str, str] = {}
    versions: dict[str, str] = {}
    for role in cfg.ROLES:
        why = None
        if "intel" in disabled or f"role:{role}" in disabled:
            why = "disabled by admin toggle"
        elif role not in roles:
            why = "role not built yet"
        result: dict[str, RoleOutput] = {}
        if why is None:
            try:
                result = roles[role](view) or {}
            except Exception as e:  # a broken role must never stop the recompute (F6)
                why = f"role failed: {type(e).__name__}"
                log.error(f"role {role} failed: {type(e).__name__}: {e}", extra={"event": "role.failed"})
        for dma_id in view.dmas:
            out = result.get(dma_id) if why is None else None
            outputs[dma_id][role] = out or _unavailable(role, dma_id, why or "no output for this DMA")
        # Role health, not input quality: per-DMA quality (stale feed, no sensor) shows in each
        # DMA's factor; the role itself is "degraded" only if it ran but left some DMAs without output.
        statuses = [o[role].status for o in outputs.values()]
        role_state[role] = ("unavailable" if all(st == "unavailable" for st in statuses)
                            else "degraded" if any(st == "unavailable" for st in statuses) else "ok")
        if role_state[role] != "unavailable":
            versions[role] = next(o[role].version for o in outputs.values() if o[role].status != "unavailable")
    return outputs, role_state, versions


def _next_step(agg: Aggregate) -> str:
    # A-17 replaces this with pattern-specific steps (F1–F9); always verify, never dispatch.
    if not agg.signal_roles:
        return "No unusual pattern: keep monitoring"
    return "Needs verification on site before any excavation"


def _assess(dma: DmaObservation, outs: dict[str, RoleOutput], versions: dict[str, str],
            view: ObservationView) -> FusedAssessment:
    agg = aggregate(outs)
    pattern = list(dict.fromkeys(p for r in cfg.ROLES for p in outs[r].pattern))
    evidence: dict = {}
    for r in cfg.ROLES:
        if outs[r].status != "unavailable":
            evidence.update(outs[r].evidence)
    caveats = [f"{r} role unavailable ({outs[r].evidence.get('reason', 'unknown')})"
               for r in cfg.ROLES if outs[r].status == "unavailable"]
    step = _next_step(agg)
    label = agg.confidence_label
    return FusedAssessment(
        dma_id=dma.dma_id, priority=round(agg.priority, 4), pattern=pattern,
        confidence=round(agg.confidence, 4), confidence_label=label, review_required=agg.review_required,
        factors={r: FactorView(score=outs[r].score, confidence=outs[r].confidence, status=outs[r].status)
                 for r in cfg.ROLES},
        evidence=evidence, next_step=step, caveats=caveats,
        fusion_trace=["F8"] if agg.review_required else [],
        policy_version=cfg.POLICY_VERSION, model_versions=versions,
        # Placeholder alerts from fields only; A-20 replaces them with the full EN/BN/Banglish templates.
        alert_en=f"{dma.dma_id}: priority {agg.priority:.2f}, confidence {label} ({agg.confidence:.2f}). {step}.",
        alert_bn=f"{dma.dma_id}: অগ্রাধিকার {agg.priority:.2f}, আস্থা {LABEL_BN[label]}। পরবর্তী পদক্ষেপ: মাঠে যাচাই প্রয়োজন।",
        alert_banglish=None,
    )


def _detail(conn: sqlite3.Connection, dma: DmaObservation, assessment: FusedAssessment,
            outs: dict[str, RoleOutput]) -> DmaDetail:
    series = [SeriesPoint(ts=m.ts, night_flow_kl_h=m.night_flow_kl_h, inflow_kl=m.inflow_kl,
                          metered_consumption_kl=m.metered_consumption_kl,
                          apparent_loss_kl=None if m.apparent_loss_kl is None else round(m.apparent_loss_kl, 3),
                          source=m.source, flags=list(m.flags)) for m in dma.series[-35:]]
    baseline = {}
    for name, st in dma.baseline.items():
        if st.median is not None:
            baseline[f"{name}_median"] = round(st.median, 3)
            baseline[f"{name}_mad"] = round(st.mad, 3)
    baseline["rows"] = float(dma.baseline["night_flow_kl_h"].n)
    return DmaDetail(dma_id=dma.dma_id, name=dma.info["name"], zone_code=dma.info["zone_code"],
                     assessment=assessment, series=series, baseline=baseline,
                     role_outputs=[outs[r] for r in cfg.ROLES], case=_case_summary(conn, dma.dma_id))


def _case_summary(conn: sqlite3.Connection, dma_id: str):
    try:
        from app.cases.service import case_summary  # B-05
    except ImportError:
        return None
    return case_summary(conn, dma_id)
