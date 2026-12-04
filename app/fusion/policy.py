"""Fusion policy (ARCHITECTURE.md §6.4–6.5).

A-12 implements the **aggregation** (§6.4). The numbered conflict rules F1–F9 (§6.5) are
added in A-17 on top of :func:`aggregate`; until then only the review threshold applies.

    evidence   = Σ_r∈EVIDENCE_ROLES w_r · s_r              (w renormalized over available evidence roles)
    priority   = evidence × (IMPACT_BASE + IMPACT_SCALE · s_impact)
    confidence = Σ_signal w_r·s_r·c_r / Σ_signal w_r·s_r   over evidence roles with s_r ≥ SIGNAL_MIN
                 (no evidence role with signal → mean c_r of the available evidence roles)

Impact only scales priority; it never enters confidence. A stale DMA keeps its place in the
queue (priority uses signal strength) but shows low confidence (confidence uses reliability).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.contracts import RoleOutput
from app.fusion import config as cfg


@dataclass(frozen=True)
class Aggregate:
    evidence: float
    priority: float
    confidence: float
    confidence_label: str
    review_required: bool
    available: tuple[str, ...]       # roles that produced output
    signal_roles: tuple[str, ...]    # evidence roles with s ≥ SIGNAL_MIN
    impact_used: float


def available(outputs: dict[str, RoleOutput]) -> tuple[str, ...]:
    return tuple(r for r in cfg.ROLES if r in outputs and outputs[r].status != "unavailable")


def aggregate(outputs: dict[str, RoleOutput]) -> Aggregate:
    """Combine role outputs for one DMA (§6.4)."""
    avail = available(outputs)
    ev_roles = [r for r in cfg.EVIDENCE_ROLES if r in avail]
    wsum = sum(cfg.WEIGHTS[r] for r in ev_roles)
    w = {r: cfg.WEIGHTS[r] / wsum for r in ev_roles} if wsum else {}
    evidence = sum(w[r] * outputs[r].score for r in ev_roles)
    impact = outputs["impact"].score if "impact" in avail else cfg.IMPACT_DEFAULT
    priority = evidence * (cfg.IMPACT_BASE + cfg.IMPACT_SCALE * impact)

    signal = [r for r in ev_roles if outputs[r].score >= cfg.SIGNAL_MIN]
    if signal:
        num = sum(w[r] * outputs[r].score * outputs[r].confidence for r in signal)
        den = sum(w[r] * outputs[r].score for r in signal)
        confidence = num / den
    elif ev_roles:
        confidence = sum(outputs[r].confidence for r in ev_roles) / len(ev_roles)
    else:
        confidence = 0.0
    confidence = min(confidence, cfg.CONF_MAX)
    return Aggregate(
        evidence=evidence, priority=priority, confidence=confidence,
        confidence_label=cfg.confidence_label(confidence),
        review_required=confidence < cfg.CONF_REVIEW,
        available=avail, signal_roles=tuple(signal), impact_used=impact,
    )
