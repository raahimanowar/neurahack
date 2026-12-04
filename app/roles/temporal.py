"""R1 Temporal / NRW anomaly role (ARCHITECTURE.md §6.3 R1; TASKS.md A-13).

Method (CPU, per DMA, against the DMA's **own** baseline from the observation view):

1. **Robust baseline**: median + MAD of night flow, apparent loss, consumption and inflow
   over up to 28 ``[ok]`` rows before the newest observation (A-11).
2. **Classification on the newest observation only** (history feeds the baseline, §3.1):
   - ``night_flow_uplift``      night flow ≥ +10 % vs median **and** robust z ≥ 3
   - ``apparent_loss_widening`` loss ≥ 1.5 × baseline loss **and** ≥ +15 kL/d
   - ``billing_artifact``       (loss < 0 **or** flag ``billing_batch``) **and** inflow within ±3 %
   - ``demand_surge``           consumption ≥ +5 % **and** inflow ≥ +5 % **and** night flow flat **and** loss ratio < 1.3
   - ``multi_cause``            consumption ≥ +12 % **and** night-flow uplift
3. **Score** ``s = 0.5·clip((uplift% − 5)/25) + 0.5·clip(loss_ratio − 1.2)`` (loss part only when ≥ +15 kL/d).
4. **CUSUM** (one-sided, standardized night flow): onset date of the current drift → evidence.
5. **IsolationForest** on ``[nf_z, loss_z, cons_z, inflow_z]`` fitted on the baseline → ``iforest_outlier``
   (evidence, +0.05 to s). Optional: skipped if scikit-learn is missing or the baseline is short.

Confidence ``c = c_base × q`` with ``c_base`` 0.85 (0.6 if < 7 baseline rows) and ``q`` the product
of the effective flags' quality factors (stale + estimated → 0.35). Never reads ground truth.
"""

from __future__ import annotations

from app.fusion import config as cfg
from app.obs.view import DmaObservation, MetricObs, ObservationView, parse_ts
from app.roles import register
from app.roles.base import clip, flag_quality, output, pct, r, robust_sigma

VERSION = "temporal-1.0"
FIELDS = ("night_flow_kl_h", "apparent_loss_kl", "metered_consumption_kl", "inflow_kl")


def _z(value: float | None, dma: DmaObservation, field: str) -> float | None:
    st = dma.baseline[field]
    sig = robust_sigma(st.median, st.mad)
    if value is None or sig is None:
        return None
    return (value - st.median) / sig


def cusum_onset(dma: DmaObservation) -> str | None:
    """Start of the current upward night-flow drift, or None (evidence only).

    Runs a one-sided upper CUSUM over the [ok] baseline rows plus every later row up to the
    newest observation, on night flow standardized by the baseline median/MAD.
    """
    st = dma.baseline["night_flow_kl_h"]
    sig = robust_sigma(st.median, st.mad)
    if sig is None or dma.newest is None:
        return None
    first = dma.baseline_rows[0].ts if dma.baseline_rows else dma.newest.ts
    rows = [m for m in dma.series if parse_ts(m.ts) >= parse_ts(first)]
    s, run_start, onset = 0.0, None, None
    for m in rows:
        z = (m.night_flow_kl_h - st.median) / sig
        prev = s
        s = max(0.0, s + z - cfg.CUSUM_K)
        if s > 0 and prev == 0:
            run_start = m.ts
        if s == 0:
            run_start, onset = None, None
        elif s > cfg.CUSUM_H and onset is None:
            onset = run_start
    return onset


def iforest_outlier(dma: DmaObservation) -> bool | None:
    """IsolationForest verdict for the newest observation (None when it can't run)."""
    if len(dma.baseline_rows) < cfg.IFOREST_MIN_ROWS or dma.newest is None:
        return None
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError:  # optional component (cut list #5)
        return None

    def vec(m: MetricObs) -> list[float] | None:
        zs = [_z(m.value(f), dma, f) for f in FIELDS]
        return None if any(z is None for z in zs) else zs

    train = [v for m in dma.baseline_rows if (v := vec(m)) is not None]
    x = vec(dma.newest)
    if len(train) < cfg.IFOREST_MIN_ROWS or x is None:
        return None
    model = IsolationForest(n_estimators=cfg.IFOREST_TREES, random_state=cfg.IFOREST_SEED).fit(train)
    return bool(model.predict([x])[0] == -1)


def assess(dma: DmaObservation):
    """R1 output for one DMA (None when there is no observation yet)."""
    n = dma.newest
    if n is None:
        return None
    b = dma.baseline
    nf_med, loss_med = b["night_flow_kl_h"].median, b["apparent_loss_kl"].median
    cons_med, inflow_med = b["metered_consumption_kl"].median, b["inflow_kl"].median

    uplift = pct(n.night_flow_kl_h, nf_med)
    nf_z = _z(n.night_flow_kl_h, dma, "night_flow_kl_h")
    loss = n.apparent_loss_kl
    loss_ratio = (loss / loss_med) if (loss is not None and loss_med and loss_med > 0) else None
    excess = (loss - loss_med) if (loss is not None and loss_med is not None) else None
    cons_pct = pct(n.metered_consumption_kl, cons_med)
    inflow_pct = pct(n.inflow_kl, inflow_med)
    flags = dma.effective_flags

    pattern: list[str] = []
    uplift_hit = uplift is not None and nf_z is not None and uplift >= cfg.NF_UPLIFT_MIN_PCT and nf_z >= cfg.NF_Z_MIN
    if uplift_hit:
        pattern.append("night_flow_uplift")
    if loss_ratio is not None and excess is not None and loss_ratio >= cfg.LOSS_WIDEN_RATIO \
            and excess >= cfg.LOSS_WIDEN_MIN_KL:
        pattern.append("apparent_loss_widening")
    if ((loss is not None and loss < 0) or "billing_batch" in flags) and inflow_pct is not None \
            and abs(inflow_pct) <= cfg.ARTIFACT_INFLOW_TOL_PCT:
        pattern.append("billing_artifact")
    nf_flat = uplift is not None and abs(uplift) < cfg.NF_FLAT_PCT
    if cons_pct is not None and inflow_pct is not None and cons_pct >= cfg.SURGE_MIN_PCT \
            and inflow_pct >= cfg.SURGE_MIN_PCT and nf_flat and (loss_ratio is None or loss_ratio < cfg.LOSS_FLAT_RATIO):
        pattern.append("demand_surge")
    if uplift_hit and cons_pct is not None and cons_pct >= cfg.MULTI_CAUSE_CONS_PCT:
        pattern.append("multi_cause")

    s_nf = clip(((uplift or 0.0) - cfg.NF_SCORE_OFFSET_PCT) / cfg.NF_SCORE_SPAN_PCT)
    s_loss = clip(loss_ratio - cfg.LOSS_SCORE_OFFSET) if (loss_ratio is not None and excess is not None
                                                          and excess >= cfg.LOSS_WIDEN_MIN_KL) else 0.0
    score = cfg.TEMPORAL_MIX["night_flow"] * s_nf + cfg.TEMPORAL_MIX["loss"] * s_loss
    outlier = iforest_outlier(dma)
    if outlier:
        score = clip(score + cfg.IFOREST_BONUS)

    rows = b["night_flow_kl_h"].n
    c_base = cfg.TEMPORAL_C_BASE if rows >= cfg.TEMPORAL_MIN_BASELINE else cfg.TEMPORAL_C_BASE_SHORT
    q = flag_quality(flags)
    evidence = {
        "newest_ts": n.ts, "newest_source": n.source, "effective_flags": list(flags),
        "nf_kl_h": r(n.night_flow_kl_h), "nf_baseline_kl_h": r(nf_med), "nf_uplift_pct": r(uplift, 1),
        "nf_z": r(nf_z, 2), "loss_kl": r(loss, 1), "baseline_loss_kl": r(loss_med, 1),
        "loss_ratio": r(loss_ratio, 2), "excess_loss_kl": r(excess, 1),
        "consumption_pct": r(cons_pct, 1), "inflow_pct": r(inflow_pct, 1),
        "baseline_rows": rows, "metric_quality": r(q, 3),
        # Onset only when a drift is actually present now; otherwise CUSUM noise on a flat DMA
        # would show operators a misleading "drift since <date>".
        "cusum_onset": cusum_onset(dma) if uplift_hit else None, "iforest_outlier": outlier,
    }
    return output("temporal", dma.dma_id, score=score, c_base=c_base, quality=q, pattern=pattern,
                  evidence=evidence, data_as_of=parse_ts(n.ts), version=VERSION)


@register("temporal")
def temporal(view: ObservationView) -> dict:
    """R1 over the whole view: {dma_id: RoleOutput}."""
    out = {}
    for dma_id, dma in view.dmas.items():
        res = assess(dma)
        if res is not None:
            out[dma_id] = res
    return out
