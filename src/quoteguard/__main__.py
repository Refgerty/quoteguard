"""Command line entry point, so this can gate a pipeline instead of only a test.

    quoteguard --transcript call.json --judge answer.txt --speaker customer

Exit code is 1 when any quote fails, which is what makes it usable in CI.

Transcript format is a JSON array of turns::

    [{"speaker": "agent", "text": "..."}, {"speaker": "customer", "text": "..."}]

A flat list of ``["speaker", "text"]`` pairs works too. The judge's answer is
read from a file, or from stdin when ``--judge`` is omitted.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .transcript import Transcript
from .verify import verify

_MARK = {True: "ok  ", False: "FAIL"}


def load_transcript(path: Path) -> Transcript:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise SystemExit(f"{path}: expected a JSON array of turns")

    turns = []
    for index, item in enumerate(raw):
        if isinstance(item, dict):
            try:
                turns.append((item["speaker"], item["text"]))
            except KeyError as missing:
                raise SystemExit(f"{path}: turn {index} has no {missing} field") from None
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            turns.append((item[0], item[1]))
        else:
            raise SystemExit(f"{path}: turn {index} is neither an object nor a pair")
    return Transcript.from_turns(turns)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quoteguard",
        description="Verify that the quotes in an LLM judge's answer exist in the transcript.",
    )
    parser.add_argument("--transcript", required=True, type=Path, help="JSON array of turns")
    parser.add_argument("--judge", type=Path, help="judge answer; stdin if omitted")
    parser.add_argument("--speaker", help="who the judge implies said the quoted words")
    parser.add_argument("--json", action="store_true", dest="as_json", help="machine-readable")
    parser.add_argument(
        "--paraphrase-threshold",
        type=float,
        default=0.75,
        help="below this similarity a quote counts as fabricated (default: 0.75)",
    )
    parser.add_argument(
        "--splice-gap",
        type=int,
        default=10,
        help="token distance that turns a gap into a splice (default: 10)",
    )
    parser.add_argument(
        "--quiet", action="store_true", help="print only failures"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    transcript = load_transcript(args.transcript)
    judge_text = args.judge.read_text(encoding="utf-8") if args.judge else sys.stdin.read()

    report = verify(
        judge_text,
        transcript,
        claimed_speaker=args.speaker,
        paraphrase_threshold=args.paraphrase_threshold,
        splice_gap=args.splice_gap,
    )

    if args.as_json:
        print(report.to_json())
        return 0 if report.ok else 1

    shown = report.problems if args.quiet else report.findings
    for finding in shown:
        print(
            f"{_MARK[finding.passes]} {finding.verdict.value:<14} "
            f"score={finding.score:.2f}  {finding.quote!r}"
        )
        if finding.note:
            print(f"     -> {finding.note}")
        if finding.source_text and not finding.passes:
            print(f"     -> closest in transcript: {finding.source_text!r}")

    total, bad = len(report.findings), len(report.problems)
    print(f"\n{total} quotes checked, {bad} problems", file=sys.stderr)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
