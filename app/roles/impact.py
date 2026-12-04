"""R4 Impact role (ARCHITECTURE.md §6.3 R4, §6.4; TASKS.md A-16).

How much it matters **if** the suspicion is real. Impact only scales priority
(``priority = evidence × (0.6 + 0.4·s_impact)``); it never creates suspicion and never
enters confidence (§6.4).

    s = 0.5 · clip(excess_loss_kl / 100) + 0.3 · critical + 0.2 · clip(population / 60000)

- **excess loss**: newest apparent loss − the DMA's baseline median (same observation view as R1;
  negative, e.g. a billing artifact, counts as 0). The lost volume weighs most.
- **critical**: sites in the DMA **or** within 400 m of its centroid (haversine):
  max{hospital 1, clinic 0.8, school 0.6, other 0.3} + 0.1 per extra site, capped at 1
  (brief §2: "impact on nearby schools and clinics").
- **population**: ``dma_master.population_est``.

Confidence ``c = 0.9 × q_temporal``: the loss estimate comes from the same metrics as R1, so stale
or estimated metrics lower it the same way.
"""

from __future__ import annotations

from app.fusion import config as cfg
from app.obs.view import DmaObservation, ObservationView
from app.roles import register
from app.roles.base import clip, flag_quality, haversine_m, output, r

VERSION = "impact-1.0"


def _critical(dma: DmaObservation, all_sites: list[dict]) -> tuple[float, list[dict]]:
    lat, lon = dma.info["centroid_lat"], dma.info["centroid_lon"]
    near = []
    for s in all_sites:
        dist = haversine_m(lat, lon, s["lat"], s["lon"])
        if s["dma_id"] == dma.dma_id or dist <= cfg.CRITICAL_RADIUS_M:
            near.append({**s, "distance_m": round(dist)})
    if not near:
        return 0.0, []
    near.sort(key=lambda s: (-cfg.CRITICAL_WEIGHT.get(s["site_type"], 0.0), s["distance_m"]))
    score = min(1.0, cfg.CRITICAL_WEIGHT.get(near[0]["site_type"], 0.0) + cfg.CRITICAL_EXTRA * (len(near) - 1))
    return score, near


def assess(dma: DmaObservation, all_sites: list[dict]):
    n = dma.newest
    loss_med = dma.baseline["apparent_loss_kl"].median
    excess = None
    if n is not None and n.apparent_loss_kl is not None and loss_med is not None:
        excess = n.apparent_loss_kl - loss_med
    loss_part = clip((excess or 0.0) / cfg.IMPACT_LOSS_FULL_KL)
    critical, sites = _critical(dma, all_sites)
    pop = dma.info.get("population_est") or 0
    pop_part = clip(pop / cfg.IMPACT_POP_FULL)
    terms = {"loss": cfg.IMPACT_MIX["loss"] * loss_part, "critical": cfg.IMPACT_MIX["critical"] * critical,
             "population": cfg.IMPACT_MIX["population"] * pop_part}
    q = flag_quality(dma.effective_flags) if n is not None else 1.0
    evidence = {
        "impact_loss_term": r(terms["loss"]), "impact_critical_term": r(terms["critical"]),
        "impact_population_term": r(terms["population"]), "excess_loss_kl": r(excess, 1),
        "critical_sites": [s["site_id"] for s in sites],
        "critical_site_types": [s["site_type"] for s in sites],
        "critical_sites_detail": [{"site_id": s["site_id"], "name": s["name"], "type": s["site_type"],
                                   "distance_m": s["distance_m"]} for s in sites],
        "nearest_critical_m": sites[0]["distance_m"] if sites else None, "population": pop,
    }
    return output("impact", dma.dma_id, score=sum(terms.values()), c_base=cfg.IMPACT_C_BASE, quality=q,
                  pattern=[], evidence=evidence, data_as_of=None, version=VERSION)


@register("impact")
def impact(view: ObservationView) -> dict:
    """R4 over the whole view: one output per DMA."""
    all_sites = [s for d in view.dmas.values() for s in d.critical_sites]
    return {dma_id: assess(dma, all_sites) for dma_id, dma in view.dmas.items()}
