"""Fusion policy (ARCHITECTURE.md §6.4–6.5).

:func:`aggregate` implements §6.4; :func:`decide` applies the numbered conflict rules F1–F9
(§6.5, A-17) on top of it. F10 (near-tie → larger lost volume first) lives in the ranker.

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


# ======================================================================== rules F1–F9 (A-17)
from datetime import datetime  # noqa: E402

from app.obs.view import DmaObservation, parse_ts  # noqa: E402

ROLE_LABEL = {"temporal": "R1 temporal", "hydraulic": "R2 hydraulic", "reports": "R3 reports", "impact": "R4 impact"}
STEP_LOSS = "Acoustic crew: verify before excavation"
STEP_PRESSURE = "Pressure survey: verify low pressure on site"
STEP_REPORTS = "Verify on site: reports only, meter and pressure signals flat"
STEP_ARTIFACT = "Meter audit / DMA review"
STEP_SURGE = "DMA review: demand surge, no loss signal"
STEP_MONITOR = "No unusual pattern: keep monitoring"


@dataclass
class Decision:
    priority: float
    confidence: float
    confidence_label: str
    review_required: bool
    pattern: list[str]
    next_step: str
    caveats: list[str]
    evidence_frozen_at: datetime | None
    disagreements: list[str]
    alternatives: list[str]
    human_decides: list[str]
    fusion_trace: list[str]
    unranked: bool


def _hhmm(ts: str) -> str:
    return parse_ts(ts).strftime("%H:%MZ")


def decide(outputs: dict[str, RoleOutput], dma: DmaObservation) -> Decision:
    """Apply F1–F9 (ARCH §6.5) in order: classify → boosts → multipliers → caps → review."""
    agg = aggregate(outputs)
    get = lambda r: outputs.get(r)  # noqa: E731
    avail = set(agg.available)
    s = {r: (outputs[r].score if r in avail else 0.0) for r in cfg.ROLES}
    t_pat = get("temporal").pattern if "temporal" in avail else []
    pattern = list(dict.fromkeys(p for r in cfg.ROLES if r in avail for p in outputs[r].pattern))
    uplift = "night_flow_uplift" in t_pat
    loss_signal = uplift or "apparent_loss_widening" in t_pat

    prio, conf = agg.priority, agg.confidence
    trace: list[str] = []
    caveats: list[str] = []
    disagreements: list[str] = []
    alternatives: list[str] = []
    human: list[str] = []
    review, unranked, frozen = False, False, None
    step = None

    # ---- classify
    if "billing_artifact" in t_pat and not uplift:                                        # F1
        trace.append("F1")
        prio *= cfg.PRIORITY_MULT_ARTIFACT
        unranked, review, step = True, True, STEP_ARTIFACT
        disagreements.append("Billing batch: metered consumption up while inflow stayed flat (negative apparent loss)")
        alternatives.append("Treat as physical loss: not supported, inflow is flat")
        human.append("Confirm the billing batch with the meter-reading team")
    if "demand_surge" in t_pat and not uplift:                                            # F2
        trace.append("F2")
        prio *= cfg.PRIORITY_MULT_SURGE_ONLY
        step = step or STEP_SURGE
        alternatives.append("Suspected loss: not supported, night flow is flat")
    if "multi_cause" in t_pat:                                                            # F7
        trace.append("F7")
        disagreements.append("Demand surge and suspected physical loss together: consumption and night flow both up")
        human.append("How much of the extra inflow is demand vs. loss")

    # ---- boosts
    agreeing = [r for r in ("temporal", "hydraulic", "reports") if r in avail and s[r] >= cfg.AGREE_MIN]
    if len(agreeing) >= 2 and all(outputs[r].status == "ok" for r in agreeing):           # F4
        trace.append("F4")
        conf += cfg.CONF_AGREE_BOOST

    # ---- multipliers
    down = [r for r in cfg.ROLES if r not in avail]
    if down:                                                                              # F6
        trace.append("F6")
        conf *= cfg.CONF_ROLE_DOWN_MULT
        for r in down:
            why = outputs[r].evidence.get("reason", "unavailable") if r in outputs else "unavailable"
            caveats.append(f"{ROLE_LABEL[r]} unavailable ({why}); fused from the remaining roles")

    # ---- caps
    if s["reports"] >= cfg.REPORTS_HIGH and s["temporal"] < cfg.SIGNAL_MIN and s["hydraulic"] < cfg.SIGNAL_MIN:  # F3
        trace.append("F3")
        pattern.append("report_driven")
        prio *= cfg.PRIORITY_MULT_REPORT_ONLY
        conf = min(conf, cfg.CONF_CAP_REPORT_ONLY)
        review, step = True, STEP_REPORTS
        disagreements.append("Citizen reports rising while meter and pressure signals stay flat")
        alternatives += ["Acoustic survey if the metrics start to move", "Call-back / ward-booth check"]
        human.append("Whether the reports describe a real outage (verification first)")

    q_t = outputs["temporal"].evidence.get("metric_quality", 1.0) if "temporal" in avail else 1.0
    bad = [x for x in dma.sensors if x["feed_status"] in ("stale", "offline")]
    if q_t < 1.0 or bad:                                                                  # F5
        trace.append("F5")
        offline = any(x["feed_status"] == "offline" for x in bad)
        conf = min(conf, cfg.CONF_CAP_OFFLINE if offline else cfg.CONF_CAP_STALE)
        review = True
        lives = [x["last_live_at"] for x in bad if x.get("last_live_at")]
        if lives:
            first = min(lives, key=parse_ts)
            frozen = parse_ts(first)
        elif dma.newest is not None:
            frozen = parse_ts(dma.newest.ts)
        for x in bad:
            since = x.get("last_live_at")
            caveats.append(f"Pressure feed {x['feed_status']} since {since}. Assessment uses data up to {_hhmm(since)}."
                           if since else f"Pressure feed {x['feed_status']} ({x['sensor_id']}).")
        if q_t < 1.0:
            flags = "|".join(f for f in dma.effective_flags if f != "ok")
            caveats.append(f"Meter data flagged {flags}" + (f" since {dma.status_since}" if dma.status_since else "")
                           + "; confidence capped.")
        if loss_signal:
            disagreements.append(f"Night-flow uplift while the pressure feed is {'offline' if offline else 'stale'}")
        alternatives.append("Wait for live pressure data before deciding")

    # ---- always
    conf = min(conf, cfg.CONF_MAX)

    # ---- review
    if conf < cfg.CONF_REVIEW:                                                            # F8
        trace.append("F8")
        review = True

    hyd = outputs["hydraulic"].evidence if "hydraulic" in avail else {}
    if hyd.get("pressure_note"):
        disagreements.append(hyd["pressure_note"].capitalize())
    if step is None:
        if loss_signal:
            step = STEP_LOSS
            alternatives.append("DMA step test / night-flow check before the crew goes out")
            human.append("Whether to excavate after acoustic verification")
        elif "pressure_stress" in pattern:
            step = STEP_PRESSURE
        else:
            step = STEP_MONITOR
    return Decision(
        priority=prio, confidence=conf, confidence_label=cfg.confidence_label(conf), review_required=review,
        pattern=list(dict.fromkeys(pattern)), next_step=step, caveats=caveats, evidence_frozen_at=frozen,
        disagreements=list(dict.fromkeys(disagreements)), alternatives=list(dict.fromkeys(alternatives)),
        human_decides=list(dict.fromkeys(human)), fusion_trace=trace, unranked=unranked,
    )
