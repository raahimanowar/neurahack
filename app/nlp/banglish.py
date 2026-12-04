"""Language re-detection for citizen reports (ARCHITECTURE.md §5.2).

The pack's ``language`` labels are not reliable (CONTEXT.md §12.5): RPT-1010 and
RPT-1020 are Banglish (Bangla written in Latin script) but labelled ``en``, and
RPT-1003 is pure Bangla labelled ``mixed``. Ingest keeps the original label in
``language_raw`` and stores the result of :func:`detect_language` in
``language_detected``.

Labels returned:
- ``bn``      Bangla script (Latin words allowed only as minor tokens such as IDs)
- ``mixed``   substantial Bangla script **and** Latin words
- ``bn_latn`` Banglish: Latin script with Bangla vocabulary
- ``en``      English
"""

from __future__ import annotations

import re
from typing import Literal

from app.nlp.normalize import has_bengali, normalize_text

Language = Literal["bn", "mixed", "bn_latn", "en"]

# Common Bangla words written in Latin script in water complaints.
# One "strong" hit is enough; "weak" tokens are short or also English-like,
# so they need a second hit.
BANGLISH_STRONG = frozenset({
    "pani", "panir", "chap", "chaap", "kom", "nai", "nei", "ase", "ashe", "asche",
    "ashche", "matro", "ekdom", "khub", "pacchi", "pachhi", "theke", "jonno",
    "keno", "kothay", "dhore", "raat", "shokal", "bikal", "bondho",
    "lagbe", "hocche", "hochhe", "parchi", "parchhi", "ache", "achhe",
})
# Short or English-looking tokens ("na", "pai", "e") need a second hit.
BANGLISH_WEAK = frozenset({"e", "o", "r", "te", "er", "ke", "na", "pai", "bhai", "apa"})

# Latin words of 2+ letters; used to tell "bn" from "mixed".
_LATIN_WORD = re.compile(r"[a-z]{2,}")


def detect_language(text: str | None) -> Language:
    """Detect the language of a report's text (see module docstring)."""
    norm = normalize_text(text)
    if not norm:
        return "en"
    latin_words = _LATIN_WORD.findall(norm)
    if has_bengali(norm):
        # Two or more real Latin words next to Bangla script → mixed.
        return "mixed" if len(latin_words) >= 2 else "bn"
    tokens = norm.split()
    strong = sum(t in BANGLISH_STRONG for t in tokens)
    weak = sum(t in BANGLISH_WEAK for t in tokens)
    if strong >= 1 or weak >= 2:
        return "bn_latn"
    return "en"
