"""Landmark / alias → DMA lookup for citizen reports (ARCHITECTURE.md §5.2).

Resolution order for one report:
1. ``dma_id_hint`` (if present)            → source "hint"
2. the ``landmark`` column via aliases      → source "landmark"
3. the report text via aliases              → source "text"
4. nothing, or an ambiguous place name      → dma_id None, needs_review True

Matching is on normalized text (NFC, lowercase, chandrabindu dropped, Bangla
digits → ASCII, punctuation → space). Latin aliases match whole words; Bangla
aliases match as substrings, because Bangla attaches case endings to the word
("বেড়িবাধে" = "বেড়িবাধ" + "এ").

Ambiguity: the README says text such as "Mirpur" alone must be flagged for review,
not guessed. Any first word of a multi-word alias that leads to two or more
different DMAs (e.g. "mirpur" → MDP-007 via "Mirpur 10", MDP-019 via "Mirpur 12")
is an *ambiguous stem*: if it appears without a full alias, the report is flagged.
The gazetteer is incomplete by design; unmatched reports are flagged, never guessed.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal

from app.nlp.normalize import has_bengali, normalize_text

GeoSource = Literal["hint", "landmark", "text", "none"]


@dataclass(frozen=True)
class Alias:
    norm: str  # normalized alias text
    dma_id: str
    landmark_id: str
    bengali: bool


@dataclass(frozen=True)
class GeoMatch:
    dma_id: str | None
    source: GeoSource
    needs_review: bool
    matched: str | None = None  # the alias (normalized) that matched
    candidates: tuple[str, ...] = ()  # DMAs considered when ambiguous
    note: str | None = None


def _norm(text: str | None) -> str:
    return normalize_text(text, ascii_digits=True)


@dataclass
class Gazetteer:
    aliases: list[Alias]
    ambiguous_stems: dict[str, tuple[str, ...]] = field(default_factory=dict)

    # ------------------------------------------------------------------ build
    @classmethod
    def from_rows(cls, rows: Iterable[dict]) -> "Gazetteer":
        aliases: list[Alias] = []
        seen: set[tuple[str, str]] = set()
        for row in rows:
            names = [row["landmark"], *row["aliases"].split("|")]
            for name in names:
                n = _norm(name)
                if n and (n, row["dma_id"]) not in seen:
                    seen.add((n, row["dma_id"]))
                    aliases.append(Alias(n, row["dma_id"], row["landmark_id"], has_bengali(n)))
        # Longest alias first, so "mirpur 10" wins over a shorter overlapping alias.
        aliases.sort(key=lambda a: len(a.norm), reverse=True)
        return cls(aliases=aliases, ambiguous_stems=cls._find_ambiguous_stems(aliases))

    @classmethod
    def from_csv(cls, path: str | Path) -> "Gazetteer":
        with open(path, encoding="utf-8", newline="") as fh:
            return cls.from_rows(csv.DictReader(fh))

    @staticmethod
    def _find_ambiguous_stems(aliases: list[Alias]) -> dict[str, tuple[str, ...]]:
        full = {a.norm for a in aliases}
        stems: dict[str, set[str]] = {}
        for a in aliases:
            parts = a.norm.split()
            if len(parts) >= 2:
                stems.setdefault(parts[0], set()).add(a.dma_id)
        return {s: tuple(sorted(d)) for s, d in stems.items() if len(d) >= 2 and s not in full}

    # ------------------------------------------------------------------ match
    def _find(self, text: str) -> list[Alias]:
        """All aliases present in normalized ``text`` (longest first, non-overlapping)."""
        hits: list[Alias] = []
        taken: list[tuple[int, int]] = []
        for a in self.aliases:
            if a.bengali:
                spans = [(m.start(), m.end()) for m in re.finditer(re.escape(a.norm), text)]
            else:
                pat = r"(?<![\w])" + re.escape(a.norm) + r"(?![\w])"
                spans = [(m.start(), m.end()) for m in re.finditer(pat, text)]
            for s, e in spans:
                if not any(s < te and ts < e for ts, te in taken):
                    taken.append((s, e))
                    hits.append(a)
        return hits

    def _resolve(self, text: str, source: GeoSource) -> GeoMatch | None:
        norm = _norm(text)
        if not norm:
            return None
        hits = self._find(norm)
        dmas = sorted({h.dma_id for h in hits})
        if len(dmas) == 1:
            return GeoMatch(dmas[0], source, False, matched=hits[0].norm)
        if len(dmas) > 1:
            return GeoMatch(None, source, True, candidates=tuple(dmas),
                            note=f"{source} matches several DMAs")
        tokens = set(norm.split())
        for stem, cands in self.ambiguous_stems.items():
            if stem in tokens or (has_bengali(stem) and stem in norm):
                return GeoMatch(None, source, True, matched=stem, candidates=cands,
                                note=f"ambiguous place name '{stem}'")
        return None

    def locate(self, *, text: str | None = None, landmark: str | None = None,
               dma_id_hint: str | None = None) -> GeoMatch:
        """Map one report to a DMA (see module docstring for the order)."""
        hint = (dma_id_hint or "").strip() or None
        by_landmark = self._resolve(landmark or "", "landmark")
        if hint:
            if by_landmark and by_landmark.dma_id and by_landmark.dma_id != hint:
                return GeoMatch(hint, "hint", True, candidates=(hint, by_landmark.dma_id),
                                note="dma_id_hint disagrees with landmark")
            return GeoMatch(hint, "hint", False)
        if by_landmark and by_landmark.dma_id:
            return by_landmark
        by_text = self._resolve(text or "", "text")
        if by_text and by_text.dma_id:
            return by_text
        # Prefer the landmark's ambiguity info, then the text's.
        flagged = by_landmark or by_text
        if flagged:
            return flagged
        return GeoMatch(None, "none", True, note="no landmark or alias match")
