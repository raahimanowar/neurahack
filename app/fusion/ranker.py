"""Ranking (ARCHITECTURE.md §4 step 4, §6.5 F10).

Ranked items are sorted by priority (highest first), then **F10 (owner decision, A-17)**: when two
neighbouring items are closer than ``TIE_EPS`` in priority, the one with the larger estimated lost
volume (``excess_loss_kl``) goes first ("same suspicion → send the crew to the bigger leak"); both
items get ``F10`` in their ``fusion_trace``. Ties that remain fall back to the DMA id, so the order is
always deterministic. Unranked items (F1 artifacts) keep ``rank=None``.
The crew allocator and ``canonical_snapshot`` (A-18) live here too.
"""

from __future__ import annotations

from app.contracts import FusedAssessment
from app.fusion import config as cfg


def _loss(a: FusedAssessment) -> float:
    v = a.evidence.get("excess_loss_kl")
    return float(v) if isinstance(v, (int, float)) else 0.0


def rank(items: list[FusedAssessment]) -> list[FusedAssessment]:
    """Return the items ordered by priority (+ F10 near-tie rule) with ranks 1..n."""
    ordered = sorted(items, key=lambda a: (-round(a.priority, 9), a.dma_id))
    f10: set[str] = set()
    swapped = True
    while swapped:  # bubble neighbours inside the tie window; terminates (finite, strictly improves loss order)
        swapped = False
        for i in range(len(ordered) - 1):
            a, b = ordered[i], ordered[i + 1]
            if abs(a.priority - b.priority) < cfg.TIE_EPS and _loss(b) > _loss(a) and a.priority > 0:
                ordered[i], ordered[i + 1] = b, a
                f10 |= {a.dma_id, b.dma_id}
                swapped = True
    out = []
    for i, a in enumerate(ordered, start=1):
        trace = a.fusion_trace + (["F10"] if a.dma_id in f10 and "F10" not in a.fusion_trace else [])
        out.append(a.model_copy(update={"rank": i, "fusion_trace": trace}))
    return out


# ------------------------------------------------------------------ canonical snapshot (ARCH §16.2, A-18)
import hashlib  # noqa: E402
import json  # noqa: E402

from app.contracts import QueueSnapshot  # noqa: E402

VOLATILE = {"snapshot_version", "generated_at", "recompute_ms"}
SET_LIKE = {"pattern", "caveats", "disagreements", "alternatives", "human_decides", "critical_sites",
            "critical_site_types", "report_channels", "report_languages", "effective_flags"}


def _canon(value, key: str | None = None):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {k: _canon(v, k) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, list):
        items = [_canon(v) for v in value]
        if key in SET_LIKE:
            return sorted(items, key=lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False))
        return items
    return value


def canonical_snapshot(s: QueueSnapshot) -> str:
    """sha256 of the snapshot's meaning: volatile keys dropped, items sorted by DMA, set-like lists
    sorted, floats rounded to 4 decimals (``fusion_trace`` keeps its rule order)."""
    doc = _canon(s.model_dump(mode="json"))
    for key in ("items", "unranked"):
        doc[key] = sorted(doc.get(key, []), key=lambda a: a["dma_id"])
    blob = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
