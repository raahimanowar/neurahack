"""Text normalization for citizen reports (ARCHITECTURE.md §6.2 `REPORT_TEXT_NORM`).

Steps, in order: Unicode NFC → lowercase → drop chandrabindu (U+0981) →
punctuation to space → collapse whitespace.

NFC matters for Bangla: it decomposes ড় / ঢ় / য় into base + nukta, so precomposed
and decomposed spellings compare equal. Dropping the chandrabindu makes
"বেড়িবাধ" and "বেড়িবাঁধ" identical, which the data pack uses interchangeably.
"""

from __future__ import annotations

import re
import unicodedata

CHANDRABINDU = "ঁ"
BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# \w keeps letters, digits and underscore in every script. Bangla vowel signs and
# the virama are category Mn/Mc, which \w does not include, so keep them explicitly.
_PUNCT = re.compile(r"[^\w\sঀ-৿]|_", re.UNICODE)
_SPACES = re.compile(r"\s+")


def normalize_text(text: str | None, *, ascii_digits: bool = False) -> str:
    """Normalize report text for matching and TF-IDF.

    ``ascii_digits=True`` also maps Bangla digits to ASCII (used for gazetteer
    matching so "ধানমন্ডি ২৭" and "ধানমন্ডি 27" agree). TF-IDF keeps the default.
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFC", text).lower().replace(CHANDRABINDU, "")
    if ascii_digits:
        t = t.translate(BENGALI_DIGITS)
    t = _PUNCT.sub(" ", t)
    return _SPACES.sub(" ", t).strip()


def has_bengali(text: str) -> bool:
    """True if the text contains any character from the Bengali Unicode block."""
    return any("ঀ" <= ch <= "৿" for ch in text)
