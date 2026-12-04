"""Fallback ranker (ARCHITECTURE.md §6.9, §4, §10; brief §10 "Model service unavailable"; TASKS.md A-19).

Used when the intelligence layer is switched off (admin toggle ``intel``) or every role failed.
It reads the observation view only, never a role:

    priority = 0.6 · clip((night-flow % over the 7-row median − 5) / 25)
             + 0.25 · clip(oldest open leak / pressure WO age / 14 days)
             + 0.15 · [critical site in the DMA]

Every item is ``review_required`` with low confidence, ``mode="fallback"``, policy ``fallback-1.0``.
The artifact rule F1 still applies (negative loss or a billing flag without a night-flow rise →
unranked, meter audit). Next steps stay "verify", never "dispatch".
"""

from __future__ import annotations

import statistics

from app.contracts import FactorView, FusedAssessment
from app.fusion import config as cfg
from app.fusion.policy import STEP_ARTIFACT, STEP_LOSS, STEP_MONITOR
from app.obs.view import DmaObservation, ObservationView, parse_ts
from app.roles.base import clip, pct, r

CAVEAT = "Fallback ranking: the intelligence layer is unavailable; rule-based order, manual review required"


def _assess(dma: DmaObservation, view: ObservationView) -> tuple[FusedAssessment, bool]:
    n = dma.newest
    base = [m.night_flow_kl_h for m in dma.baseline_rows[-cfg.FALLBACK_BASELINE_ROWS:]]
    med = statistics.median(base) if base else None
    nf_pct = pct(n.night_flow_kl_h, med) if n else None
    s_nf = clip(((nf_pct or 0.0) - cfg.NF_SCORE_OFFSET_PCT) / cfg.NF_SCORE_SPAN_PCT)
    ages = [(view.as_of - parse_ts(w["opened_at"])).total_seconds() / 86400 for w in dma.work_orders
            if w["type"] in cfg.WO_TYPES and w["status"] in cfg.WO_OPEN_STATUSES]
    s_wo = clip(max(ages) / cfg.WO_AGE_FULL_D) if ages else 0.0
    s_crit = 1.0 if dma.critical_sites else 0.0
    w = cfg.FALLBACK_WEIGHTS
    prio = w["night_flow"] * s_nf + w["wo_age"] * s_wo + w["critical"] * s_crit
    trace = ["FALLBACK"]
    artifact = n is not None and ((n.apparent_loss_kl is not None and n.apparent_loss_kl < 0)
                                  or "billing_batch" in dma.effective_flags) and s_nf == 0.0
    if artifact:                                                                     # F1 still applies
        trace.append("F1")
        prio *= cfg.PRIORITY_MULT_ARTIFACT
        step = STEP_ARTIFACT
    elif s_nf > 0:
        step = STEP_LOSS
    else:
        step = STEP_MONITOR
    conf, label = cfg.FALLBACK_CONFIDENCE, cfg.confidence_label(cfg.FALLBACK_CONFIDENCE)
    evidence = {"fallback_nf_pct": r(nf_pct, 1), "fallback_nf_median_7": r(med), "fallback_wo_age_d": r(max(ages), 1)
                if ages else None, "fallback_critical_site": bool(dma.critical_sites),
                "newest_ts": n.ts if n else None}
    a = FusedAssessment(
        dma_id=dma.dma_id, priority=round(prio, 4), pattern=["billing_artifact"] if artifact else [],
        confidence=conf, confidence_label=label, review_required=True,
        factors={role: FactorView(score=0.0, confidence=0.0, status="unavailable") for role in cfg.ROLES},
        evidence=evidence, next_step=step, caveats=[CAVEAT], fusion_trace=trace,
        human_decides=["Every item: the intelligence layer is down, so a person reviews before any crew goes out"],
        policy_version=cfg.FALLBACK_POLICY_VERSION, model_versions={},
        alert_en="", alert_bn="", alert_banglish=None,   # filled by app.fusion.explain (A-20)
    )
    return a, artifact


def fallback_assess(view: ObservationView) -> list[tuple[FusedAssessment, bool]]:
    """(assessment, unranked?) for every DMA, from the observation view only."""
    return [_assess(dma, view) for dma in view.dmas.values()]
