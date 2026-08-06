#!/usr/bin/env python3
"""How long does checking take on a transcript that is not a toy?

The matcher slides a window over the transcript, so cost is linear in transcript
length and in the number of quotes. The question worth answering is whether the
constant is small enough to sit in a test suite, not what the complexity class
is.

    python bench/scale.py
"""

from __future__ import annotations

import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quoteguard import Transcript, verify  # noqa: E402

VOCAB = (
    "guten tag angebot preis euro versand kunde farbe set tuch haus tochter "
    "danke bitte gerne verstehe wunsche schonen morgen abend telefon karte "
    "lieferung woche montag freitag bestellung rechnung adresse strasse"
).split()

JUDGE = (
    'Belege: "danke bitte gerne verstehe wunsche" und '
    '"die lieferung kommt am montag zu ihnen" und '
    '"bestellung rechnung adresse strasse karte".'
)

SIZES = (40, 200, 1_000, 4_000)
REPEATS = 3


def synthetic_call(turns: int, seed: int = 3) -> Transcript:
    rng = random.Random(seed)
    rows = []
    for index in range(turns):
        speaker = "agent" if index % 2 == 0 else "customer"
        words = " ".join(rng.choice(VOCAB) for _ in range(rng.randint(6, 18)))
        rows.append((speaker, words))
    return Transcript.from_turns(rows)


def main() -> int:
    print("| transcript | tokens | quotes | time |")
    print("|---|---|---|---|")
    for turns in SIZES:
        transcript = synthetic_call(turns)
        best = float("inf")
        report = None
        for _ in range(REPEATS):
            started = time.perf_counter()
            report = verify(JUDGE, transcript, claimed_speaker="customer")
            best = min(best, time.perf_counter() - started)
        print(
            f"| {turns} turns | {len(transcript.tokens):,} | "
            f"{len(report.findings)} | {best * 1000:.0f} ms |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
