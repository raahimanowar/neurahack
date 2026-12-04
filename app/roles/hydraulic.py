"""R2 Hydraulic / stress role (ARCHITECTURE.md §6.3 R2, §3.3; TASKS.md A-15).

Hybrid rules over the observation view (A-11), per DMA:

- **pressure term**: strongest pressure event that started by ``as_of``:
  severity weight {low 0.3, medium 0.6, high 0.9} × (1 if still open, else 0.5^(hours since end / 12)).
  **Pressure vs demand** (brief §7): if the newest observation's consumption is ≥ +5 % over the
  baseline, the term × 0.7 and the evidence notes "low pressure may be demand-driven".
- **work-order term**: oldest-acting open/assigned ``suspected_leak`` / ``pressure_survey`` work order:
  ``clip(age_days / 14) · 0.6 + 0.2 · [sla_hours_remaining < 48]``. Meter audits don't count, and
  closed work orders drop out (Scenario E). ``sla_hours_remaining`` is the value carried by the
  work-order record (the pack gives it as a snapshot field).
- ``s = 0.6 · pressure + 0.4 · wo``; pattern ``pressure_stress`` when the pressure term ≥ 0.3.

Confidence ``c = 0.8 × q`` where ``q`` comes from the DMA's pressure-sensor feed status, which is
**status-driven** (§3.3): live 1 · stale 0.4 · offline 0.25 · no sensor 0.5 (worst sensor wins).
"""

from __future__ import annotations

from datetime import datetime

from app.fusion import config as cfg
from app.obs.view import DmaObservation, ObservationView, parse_ts
from app.roles import register
from app.roles.base import clip, output, pct, r

VERSION = "hydraulic-1.0"


def _pressure(dma: DmaObservation, as_of: datetime) -> tuple[float, dict]:
    best, ev = 0.0, {}
    for e in dma.pressure_events:
        w = cfg.SEVERITY_WEIGHT.get(e["severity"], 0.0)
        end = parse_ts(e["ts_end"]) if e.get("ts_end") else None
        is_open = end is None or end > as_of
        hours = 0.0 if is_open else (as_of - end).total_seconds() / 3600
        val = w * (1.0 if is_open else 0.5 ** (hours / cfg.PRESSURE_HALF_LIFE_H))
        if val > best:
            best = val
            ev = {"pressure_event": e["event_id"], "pressure_severity": e["severity"],
                  "pressure_kpa": e["pressure_kpa"], "pressure_open": is_open,
                  "pressure_hours_since_end": None if is_open else r(hours, 1)}
    return best, ev


def _work_orders(dma: DmaObservation, as_of: datetime) -> tuple[float, dict]:
    best, ev = 0.0, {}
    for w in dma.work_orders:
        if w["type"] not in cfg.WO_TYPES or w["status"] not in cfg.WO_OPEN_STATUSES:
            continue
        age_d = (as_of - parse_ts(w["opened_at"])).total_seconds() / 86400
        sla = w.get("sla_hours_remaining")
        urgent = sla is not None and sla < cfg.WO_SLA_URGENT_H
        val = clip(age_d / cfg.WO_AGE_FULL_D) * cfg.WO_AGE_WEIGHT + (cfg.WO_SLA_BONUS if urgent else 0.0)
        if val > best:
            best = val
            ev = {"wo": w["wo_id"], "wo_type": w["type"], "wo_status": w["status"], "wo_age_d": r(age_d, 1),
                  "wo_sla_hours_remaining": sla, "wo_sla_urgent": urgent}
    return best, ev


def _feed(dma: DmaObservation) -> tuple[float, dict]:
    if not dma.sensors:
        return cfg.FEED_QUALITY[None], {"feed_status": None, "sensor_id": None, "last_live_at": None}
    worst = min(dma.sensors, key=lambda s: cfg.FEED_QUALITY.get(s["feed_status"], cfg.FEED_QUALITY[None]))
    q = cfg.FEED_QUALITY.get(worst["feed_status"], cfg.FEED_QUALITY[None])
    return q, {"feed_status": worst["feed_status"], "sensor_id": worst["sensor_id"],
               "last_live_at": worst.get("last_live_at")}


def assess(dma: DmaObservation, as_of: datetime):
    pressure, p_ev = _pressure(dma, as_of)
    cons_pct = pct(dma.newest.metered_consumption_kl, dma.baseline["metered_consumption_kl"].median) \
        if dma.newest else None
    demand = cons_pct is not None and cons_pct >= cfg.DEMAND_DISCOUNT_PCT
    if demand and pressure > 0:
        pressure *= cfg.DEMAND_DISCOUNT
    wo, w_ev = _work_orders(dma, as_of)
    q, f_ev = _feed(dma)
    score = cfg.HYDRAULIC_MIX["pressure"] * pressure + cfg.HYDRAULIC_MIX["wo"] * wo
    evidence = {**p_ev, **w_ev, **f_ev, "pressure_term": r(pressure), "wo_term": r(wo),
                "demand_discount": demand and bool(p_ev), "feed_quality": q}
    if demand and p_ev:
        evidence["pressure_note"] = f"low pressure may be demand-driven (consumption {cons_pct:+.1f} %)"
    pattern = ["pressure_stress"] if pressure >= cfg.PRESSURE_STRESS_MIN else []
    last_live = f_ev.get("last_live_at")
    return output("hydraulic", dma.dma_id, score=score, c_base=cfg.HYDRAULIC_C_BASE, quality=q, pattern=pattern,
                  evidence=evidence, data_as_of=parse_ts(last_live) if last_live else None, version=VERSION)


@register("hydraulic")
def hydraulic(view: ObservationView) -> dict:
    """R2 over the whole view: one output per DMA."""
    return {dma_id: assess(dma, view.as_of) for dma_id, dma in view.dmas.items()}
