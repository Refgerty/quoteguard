"""Pull the quoted spans out of a judge's answer.

Models mix quote glyphs freely, often within one answer: German typographic
quotes for one citation, straight ASCII for the next. Missing a citation because
of the glyph would mean silently not checking it, which is worse than a false
positive, so every common pair is handled.

Apostrophes are the awkward case. A straight `'` opens a quote in some outputs
and is an elision inside a word in others. A candidate is only accepted as a
quote if the opening mark is not glued to a letter on its left.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["Quote", "extract_quotes"]

# Opening glyph -> the closing glyph(s) that legitimately terminate it.
_PAIRS = {
    '"': '"',
    "“": "”",
    "„": "“”",
    "‟": "”",
    "«": "»",
    "‹": "›",
    "‘": "’",
    "'": "'",
}
_MIN_WORDS = 2


@dataclass(frozen=True)
class Quote:
    """A quoted span found in the judge's answer."""

    text: str
    start: int  # character offset of the opening glyph
    end: int  # character offset just past the closing glyph

    @property
    def word_count(self) -> int:
        return len(self.text.split())


def _is_word_char(char: str) -> bool:
    return char.isalnum() or char == "_"


def extract_quotes(text: str, min_words: int = _MIN_WORDS) -> list[Quote]:
    """Return the quoted spans, outermost first, non-overlapping.

    :param min_words: spans shorter than this are dropped. A one-word "quote"
        carries no evidential weight and matches almost any transcript by
        chance, so checking it would only produce noise.
    """
    found: list[Quote] = []
    position = 0
    length = len(text)

    while position < length:
        char = text[position]
        closers = _PAIRS.get(char)
        if not closers:
            position += 1
            continue

        # An apostrophe glued to a preceding letter is an elision, not a quote.
        if char in "'‘" and position > 0 and _is_word_char(text[position - 1]):
            position += 1
            continue

        closing = _find_closing(text, position + 1, closers)
        if closing is None:
            position += 1
            continue

        inner = text[position + 1 : closing].strip()
        if len(inner.split()) >= min_words:
            found.append(Quote(text=inner, start=position, end=closing + 1))
            position = closing + 1
        else:
            position += 1

    return found


def _find_closing(text: str, start: int, closers: str) -> int | None:
    for index in range(start, len(text)):
        if text[index] in closers:
            # A closing apostrophe glued to a letter on both sides is an elision.
            if text[index] in "'’" and index + 1 < len(text) and _is_word_char(text[index + 1]):
                continue
            return index
    return None


def strip_quotes(text: str) -> str:
    """Remove the outer quote glyphs from a string, if present."""
    return re.sub(rf"^[{re.escape(''.join(_PAIRS))}]|[\"”“’'»›]$", "", text.strip())
