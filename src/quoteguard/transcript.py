"""The source of truth a quote is checked against.

A transcript is a sequence of turns, each with a speaker. Flattening it into one
token stream makes matching simple, but the speaker of every token has to
survive the flattening: a quote that exists in the transcript but was said by
the agent rather than the customer is not evidence of what the customer wanted,
and that distinction is the whole point of checking.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .text import tokenize

__all__ = ["Turn", "Transcript"]


@dataclass(frozen=True)
class Turn:
    speaker: str
    text: str


@dataclass
class Transcript:
    turns: list[Turn]
    tokens: list[str] = field(default_factory=list, repr=False)
    token_speaker: list[str] = field(default_factory=list, repr=False)
    token_turn: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.tokens, self.token_speaker, self.token_turn = [], [], []
        for index, turn in enumerate(self.turns):
            for token in tokenize(turn.text):
                self.tokens.append(token)
                self.token_speaker.append(turn.speaker)
                self.token_turn.append(index)

    @classmethod
    def from_turns(cls, turns) -> "Transcript":
        """Build from ``[(speaker, text), ...]`` or an iterable of ``Turn``."""
        built = []
        for item in turns:
            built.append(item if isinstance(item, Turn) else Turn(item[0], item[1]))
        return cls(built)

    @property
    def speakers(self) -> list[str]:
        seen: list[str] = []
        for turn in self.turns:
            if turn.speaker not in seen:
                seen.append(turn.speaker)
        return seen

    def speakers_in(self, start: int, end: int) -> list[str]:
        """Distinct speakers covered by the token range ``[start, end)``."""
        seen: list[str] = []
        for speaker in self.token_speaker[start:end]:
            if speaker not in seen:
                seen.append(speaker)
        return seen

    def turns_in(self, start: int, end: int) -> list[int]:
        seen: list[int] = []
        for index in self.token_turn[start:end]:
            if index not in seen:
                seen.append(index)
        return seen

    def text_of(self, start: int, end: int) -> str:
        """The matched source span, as words, for putting in a report."""
        return " ".join(self.tokens[start:end])
