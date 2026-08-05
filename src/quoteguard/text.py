"""Normalisation and tokenisation.

Matching happens on words, not characters. A judge that writes `"Ja, das nehme
ich."` when the transcript holds `ja das nehme ich` is quoting correctly; a
character-level comparison would call that a mismatch and bury the real
fabrications in noise.

Normalisation is deliberately shallow. It folds away the things a model changes
for free (case, quote glyphs, dash width, spacing, trailing punctuation) and
nothing else. Stemming or stopword removal would make a paraphrase look like a
verbatim quote, which is the exact failure this library exists to catch.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["normalize", "tokenize", "QUOTE_CHARS"]

# Quote glyphs a model may produce for the same logical quote.
QUOTE_CHARS = "\"'“”„‟‘’«»‹›"

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_APOSTROPHES = dict.fromkeys(map(ord, "‘’ʼ"), "'")
_WORD = re.compile(r"[^\W_]+(?:['-][^\W_]+)*", re.UNICODE)


def normalize(text: str) -> str:
    """Case-fold, unify dashes and apostrophes, collapse whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_DASHES).translate(_APOSTROPHES)
    return re.sub(r"\s+", " ", text).strip().casefold()


def tokenize(text: str) -> list[str]:
    """Split normalised text into word tokens.

    Punctuation is dropped, internal hyphens and apostrophes are kept: German
    compounds and elisions are one word, and splitting them would let a judge
    pass off ``Kunden`` as a match for ``Kundenberater``.
    """
    return _WORD.findall(normalize(text))
