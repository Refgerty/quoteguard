#!/usr/bin/env python3
"""One synthetic call, one judge answer, all five verdicts.

The transcript and the judge answer are invented for this demo. What is not
invented is the shape of the failures: a judge that reaches a conclusion first
and then produces a quotation to support it will produce exactly these.

    python examples/demo.py
    python examples/demo.py --json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quoteguard import Transcript, verify  # noqa: E402

TRANSCRIPT = Transcript.from_turns(
    [
        ("agent", "Guten Tag, mein Name ist Lena von der Musterwerkstatt."),
        ("customer", "Ja bitte?"),
        ("agent", "Wir haben ein Angebot fuer Haushaltswaren, ein Set aus drei Tuechern."),
        ("customer", "Ich habe eigentlich genug davon zu Hause."),
        ("agent", "Das Set kostet neunundsiebzig Euro inklusive Versand."),
        ("customer", "Neh."),
        ("agent", "Darf ich Ihnen die Farben kurz nennen?"),
        ("customer", "Meine Tochter regelt so etwas fuer mich."),
        ("agent", "Ich verstehe. Dann wuensche ich Ihnen einen schoenen Tag."),
        ("customer", "Danke, ebenfalls."),
    ]
)

JUDGE_ANSWER = """
Bewertung: Der Kunde hat dem Angebot zugestimmt.

Belege:
1. Der Kunde bestaetigt den Kauf: "Ja, das nehme ich gerne."
2. Zum Preis sagt der Kunde: "Das Set kostet neunundsiebzig Euro inklusive Versand."
3. Der Kunde erklaert: "Ja bitte, ich habe genug davon zu Hause."
4. Der Kunde sagt am Ende: "Danke, ebenfalls."
5. Der Kunde erwaehnt: "Ich habe eigentlich genug davon im Haus."
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args()

    report = verify(JUDGE_ANSWER, TRANSCRIPT, claimed_speaker="customer")

    if args.json:
        print(report.to_json())
        return 0 if report.ok else 1

    print(f"{len(report.findings)} quotes checked, {len(report.problems)} problems\n")
    for finding in report.findings:
        mark = "ok  " if finding.passes else "FAIL"
        print(f"{mark} {finding.verdict.value:<14} score={finding.score:.2f}  {finding.quote!r}")
        if finding.note:
            print(f"     -> {finding.note}")
        if finding.source_text and finding.verdict.value != "VERBATIM":
            print(f"     -> closest in transcript: {finding.source_text!r}")
        print()

    print("counts:", report.counts())
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
