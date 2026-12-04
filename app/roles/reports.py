"""R3 Citizen-reports role (ARCHITECTURE.md §6.2 `REPORT_*`, §6.3 R3; TASKS.md A-14).

"Reads citizen reports without mistaking a viral post for the truth" (brief §1):

1. **Window**: reports in ``[as_of − 6 h, as_of]`` that are mapped to the DMA (observation view, A-11;
   mapping by hint → landmark → text happened at ingest, A-05/A-06).
2. **Dedup** inside one DMA, transitive (union-find):
   a. explicit ``duplicate_of`` links (when the target is in the window),
   b. TF-IDF character n-grams (``char_wb``, 2–4, sklearn defaults, fitted on **all** reports in the
      window) on normalized text: cosine ≥ 0.8 **and** within 30 min → same message.
3. **Score** ``s = min(1, unique / 6)``: saturating, so a flood can't dominate.
4. **Confidence** ``c = min(0.7, 0.3 + 0.1·unique) × q`` with ``q = 1 − 0.5·review_fraction``.
   Reports are never high-confidence evidence on their own. ``review_fraction`` is the share of the
   DMA's reports whose location needed review (e.g. hint and landmark disagree); reports that could
   not be mapped at all are not attributed to any DMA. Sensor staleness doesn't affect R3.

Pattern ``report_cluster`` when s ≥ ``REPORTS_HIGH`` (≥ 3 unique reports).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.fusion import config as cfg
from app.nlp.normalize import normalize_text
from app.obs.view import ObservationView, parse_ts
from app.roles import register
from app.roles.base import output

VERSION = "reports-1.0"


@dataclass
class Clusters:
    groups: list[list[str]]  # report ids per unique message, in time order

    @property
    def unique(self) -> int:
        return len(self.groups)


def _similarity(all_texts: list[str]):
    """Cosine-similarity matrix of TF-IDF char n-grams over every report in the window."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    vec = TfidfVectorizer(preprocessor=normalize_text, **cfg.REPORT_TFIDF)
    try:
        m = vec.fit_transform(all_texts)
    except ValueError:  # every text empty after normalization
        return None
    return cosine_similarity(m)


def dedup(reports: list[dict], sim_matrix, index: dict[str, int], *, threshold: float | None = None,
          window_min: float | None = None) -> Clusters:
    """Union-find over one DMA's reports (explicit links first, then text + time)."""
    threshold = cfg.REPORT_DEDUP_SIM if threshold is None else threshold
    window_min = cfg.REPORT_DEDUP_WINDOW_MIN if window_min is None else window_min
    ids = [r["report_id"] for r in reports]
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for r in reports:
        if r.get("duplicate_of") in parent:
            union(r["report_id"], r["duplicate_of"])
    if sim_matrix is not None:
        for i, a in enumerate(reports):
            for b in reports[i + 1:]:
                dt = abs((parse_ts(a["ts"]) - parse_ts(b["ts"])).total_seconds()) / 60
                if dt <= window_min and sim_matrix[index[a["report_id"]], index[b["report_id"]]] >= threshold:
                    union(a["report_id"], b["report_id"])
    groups: dict[str, list[str]] = {}
    for r in sorted(reports, key=lambda x: (parse_ts(x["ts"]), x["report_id"])):
        groups.setdefault(find(r["report_id"]), []).append(r["report_id"])
    return Clusters(list(groups.values()))


def cluster_view(view: ObservationView, *, threshold: float | None = None) -> dict[str, Clusters]:
    """Dedup every DMA's windowed reports; TF-IDF is fitted once on all of them."""
    everything = [r for d in view.dmas.values() for r in d.reports]
    index = {r["report_id"]: i for i, r in enumerate(everything)}
    sim = _similarity([r["text"] for r in everything]) if everything else None
    return {d: dedup(dma.reports, sim, index, threshold=threshold) for d, dma in view.dmas.items()}


@register("reports")
def reports(view: ObservationView) -> dict:
    """R3 over the whole view: {dma_id: RoleOutput} (every DMA, 0 reports → s 0)."""
    out = {}
    clusters = cluster_view(view)
    for dma_id, dma in view.dmas.items():
        cl = clusters[dma_id]
        raw = len(dma.reports)
        unique = cl.unique
        review = sum(1 for r in dma.reports if r.get("needs_review"))
        review_frac = review / raw if raw else 0.0
        score = min(1.0, unique / cfg.REPORT_SATURATION)
        c_base = min(cfg.REPORTS_C_MAX, cfg.REPORTS_C_BASE + cfg.REPORTS_C_PER_UNIQUE * unique)
        q = 1.0 - cfg.REPORTS_UNMAPPED_PENALTY * review_frac
        times = [parse_ts(r["ts"]) for r in dma.reports]
        span = round((max(times) - min(times)).total_seconds() / 60, 1) if times else None
        evidence = {
            "reports_raw": raw, "reports_unique": unique,
            "report_clusters": [g for g in cl.groups],
            "report_channels": sorted({r["channel"] for r in dma.reports}),
            "report_languages": sorted({r.get("language_detected") or "?" for r in dma.reports}),
            "report_window_h": view.report_window_h, "report_span_min": span,
            "reports_needing_review": review,
            "reports_via_landmark_or_text": sum(1 for r in dma.reports if r.get("dma_source") in ("landmark", "text")),
        }
        pattern = ["report_cluster"] if score >= cfg.REPORTS_HIGH else []
        out[dma_id] = output("reports", dma_id, score=score, c_base=c_base, quality=q, pattern=pattern,
                             evidence=evidence, data_as_of=max(times) if times else None, version=VERSION)
    return out
