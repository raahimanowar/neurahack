"""Shared helpers for intelligence roles (ARCHITECTURE.md §6.1, §6.3).

Every role returns one :class:`app.contracts.RoleOutput` per DMA it can assess, with
``score`` (signal strength), ``confidence = c_base × q`` (input reliability), ``pattern``,
numeric ``evidence`` and ``data_as_of``. Numbers come from ``app.fusion.config`` only.
"""

from __future__ import annotations

from datetime import datetime

from app.contracts import RoleOutput
from app.fusion import config as cfg


def clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def flag_quality(flags: tuple[str, ...] | list[str]) -> float:
    """Product of the quality factors of the distinct flags, clamped to [QUALITY_MIN, 1] (§6.3)."""
    q = 1.0
    for f in dict.fromkeys(flags):
        q *= cfg.FLAG_QUALITY.get(f, 1.0)
    return clip(q, cfg.QUALITY_MIN, 1.0)


def pct(value: float | None, base: float | None) -> float | None:
    """Percentage change of value vs base (None if either is missing or base is not positive)."""
    if value is None or base is None or base <= 0:
        return None
    return (value / base - 1.0) * 100.0


def robust_sigma(median: float | None, mad: float | None) -> float | None:
    if median is None or mad is None:
        return None
    return max(cfg.MAD_SCALE * mad, cfg.MAD_FLOOR_FRAC * abs(median), 1e-9)


def r(x: float | None, nd: int = 3) -> float | None:
    """Round for evidence (numbers shown to operators); None stays None."""
    return None if x is None else round(float(x), nd)


def output(role: str, dma_id: str, *, score: float, c_base: float, quality: float, pattern: list[str],
           evidence: dict, data_as_of: datetime | None, version: str) -> RoleOutput:
    return RoleOutput(role=role, dma_id=dma_id, status="degraded" if quality < 1.0 else "ok",
                      score=round(clip(score), 4), confidence=round(clip(c_base * quality), 4),
                      pattern=pattern, evidence=evidence, data_as_of=data_as_of, version=version)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    import math

    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(a))
