"""Check every quote a judge cites against the transcript it claims to cite.

Four things can be wrong with a citation, and they are not equally bad:

``VERBATIM``
    The words are in the transcript, contiguously, said by the expected
    speaker. The only passing verdict.
``PARAPHRASE``
    Close to something in the transcript but not the same words, presented
    inside quotation marks. Usually harmless drift, occasionally a changed
    meaning. Worth seeing.
``SPLICED``
    Every fragment exists, but they come from positions far apart and were
    joined into one sentence nobody said. This is the verdict that looks like a
    pass to a human reviewer skimming for keywords.
``WRONG_SPEAKER``
    The words are real and were said by the other party. A judge citing the
    agent's own sentence as proof of what the customer wanted inverts the
    conclusion while staying literally quotable.
``FABRICATED``
    Not in the transcript in any form.

The checker is deterministic and offline. Using a second model to audit the
first would inherit the failure mode being audited.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from enum import Enum

from .extract import extract_quotes
from .text import tokenize
from .transcript import Transcript

__all__ = ["Verdict", "Finding", "Report", "verify"]


class Verdict(str, Enum):
    VERBATIM = "VERBATIM"
    PARAPHRASE = "PARAPHRASE"
    SPLICED = "SPLICED"
    WRONG_SPEAKER = "WRONG_SPEAKER"
    FABRICATED = "FABRICATED"

    @property
    def passes(self) -> bool:
        return self is Verdict.VERBATIM


@dataclass
class Finding:
    quote: str
    verdict: Verdict
    score: float
    speakers: list[str] = field(default_factory=list)
    source_text: str = ""
    source_span: tuple[int, int] | None = None
    fragments: int = 1
    note: str = ""

    @property
    def passes(self) -> bool:
        return self.verdict.passes

    def to_dict(self) -> dict:
        data = asdict(self)
        data["verdict"] = self.verdict.value
        data["score"] = round(self.score, 4)
        return data


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(f.passes for f in self.findings)

    @property
    def problems(self) -> list[Finding]:
        return [f for f in self.findings if not f.passes]

    def counts(self) -> dict:
        return dict(Counter(f.verdict.value for f in self.findings))

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "quotes": len(self.findings),
            "counts": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def _window_scores(quote: list[str], source: list[str], slack: int = 3):
    """Best contiguous match of ``quote`` inside ``source``.

    Windows whose token overlap with the quote is under half are skipped before
    the expensive ratio: on a transcript most positions share nothing with the
    quote, and scoring them all is the difference between instant and slow.
    """
    if not quote or not source:
        return 0.0, None

    wanted = set(quote)
    target = len(quote)
    best_score, best_span = 0.0, None

    for length in range(max(1, target - slack), target + slack + 1):
        if length > len(source):
            continue
        for start in range(0, len(source) - length + 1):
            window = source[start : start + length]
            overlap = sum(1 for token in window if token in wanted)
            if overlap * 2 < length:
                continue
            score = SequenceMatcher(None, quote, window, autojunk=False).ratio()
            if score > best_score:
                best_score, best_span = score, (start, start + length)
                if score >= 1.0:
                    return best_score, best_span
    return best_score, best_span


def _splice(quote: list[str], source: list[str], gap: int, coverage: float):
    """Detect a quote assembled from fragments that sit far apart in the source."""
    blocks = [
        b for b in SequenceMatcher(None, quote, source, autojunk=False).get_matching_blocks()
        if b.size >= 2
    ]
    if len(blocks) < 2:
        return None

    covered = sum(b.size for b in blocks)
    if covered < coverage * len(quote):
        return None

    jumps = [
        blocks[i + 1].b - (blocks[i].b + blocks[i].size)
        for i in range(len(blocks) - 1)
    ]
    if not jumps or max(jumps) < gap:
        return None

    start = blocks[0].b
    end = blocks[-1].b + blocks[-1].size
    return covered / len(quote), (start, end), len(blocks)


def _majority_speaker(transcript: Transcript, span: tuple[int, int]) -> str | None:
    speakers = transcript.token_speaker[span[0] : span[1]]
    if not speakers:
        return None
    return Counter(speakers).most_common(1)[0][0]


def verify(
    judge_output: str,
    transcript: Transcript,
    claimed_speaker: str | None = None,
    *,
    paraphrase_threshold: float = 0.75,
    splice_gap: int = 10,
    splice_coverage: float = 0.8,
    min_words: int = 2,
) -> Report:
    """Verify every quoted span in ``judge_output`` against ``transcript``.

    :param claimed_speaker: who the judge implies said the quoted words. Leave
        ``None`` to skip attribution checking.
    :param paraphrase_threshold: below this similarity a quote counts as
        fabricated rather than reworded.
    :param splice_gap: token distance between fragments that turns a
        multi-fragment match into a splice rather than a small edit.
    """
    report = Report()
    source = transcript.tokens

    for quote in extract_quotes(judge_output, min_words=min_words):
        tokens = tokenize(quote.text)
        if not tokens:
            continue

        score, span = _window_scores(tokens, source)
        spliced = _splice(tokens, source, splice_gap, splice_coverage)

        # Splice is checked before paraphrase on purpose. Joining two distant
        # real sentences usually leaves a decent contiguous partial match, so a
        # paraphrase-first order would file the more serious defect under the
        # milder verdict. The splice only wins when it explains more of the
        # quote than the best single passage does.
        if score >= 1.0:
            verdict, note, fragments = Verdict.VERBATIM, "", 1
        elif spliced and spliced[0] > score:
            score, span, fragments = spliced
            verdict = Verdict.SPLICED
            note = f"assembled from {fragments} fragments far apart in the transcript"
        elif score >= paraphrase_threshold:
            verdict, note, fragments = Verdict.PARAPHRASE, "wording differs from the source", 1
        else:
            verdict, note, fragments = Verdict.FABRICATED, "no matching passage", 1

        speakers = transcript.speakers_in(*span) if span else []

        if claimed_speaker and span and verdict in (Verdict.VERBATIM, Verdict.PARAPHRASE):
            actual = _majority_speaker(transcript, span)
            if actual is not None and actual != claimed_speaker:
                verdict = Verdict.WRONG_SPEAKER
                note = f"said by {actual!r}, cited as {claimed_speaker!r}"

        report.findings.append(
            Finding(
                quote=quote.text,
                verdict=verdict,
                score=score,
                speakers=speakers,
                source_text=transcript.text_of(*span) if span else "",
                source_span=span,
                fragments=fragments,
                note=note,
            )
        )

    return report
