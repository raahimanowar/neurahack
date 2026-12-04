"""Ranking (ARCHITECTURE.md §4 step 4).

Ranked items are sorted by priority (highest first, DMA id as a stable tie-break) and
numbered from 1. Unranked items (e.g. billing artifacts, rule F1 in A-17) keep ``rank=None``.
The crew allocator (A-18) and ``canonical_snapshot`` (A-18) live here too.
"""

from __future__ import annotations

from app.contracts import FusedAssessment


def rank(ranked: list[FusedAssessment]) -> list[FusedAssessment]:
    """Return the items ordered by priority with ranks 1..n."""
    ordered = sorted(ranked, key=lambda a: (-round(a.priority, 9), a.dma_id))
    return [a.model_copy(update={"rank": i}) for i, a in enumerate(ordered, start=1)]
