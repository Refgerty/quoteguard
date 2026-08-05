"""quoteguard - check that an LLM judge's cited evidence is really in the source.

    from quoteguard import Transcript, verify

    transcript = Transcript.from_turns([
        ("agent", "Der Preis liegt bei 79 Euro."),
        ("customer", "Neh."),
    ])
    report = verify(judge_answer, transcript, claimed_speaker="customer")
    if not report.ok:
        for finding in report.problems:
            print(finding.verdict, finding.quote, finding.note)
"""

from .extract import Quote, extract_quotes
from .text import normalize, tokenize
from .transcript import Transcript, Turn
from .verify import Finding, Report, Verdict, verify

__version__ = "0.1.0"

__all__ = [
    "Finding",
    "Quote",
    "Report",
    "Transcript",
    "Turn",
    "Verdict",
    "extract_quotes",
    "normalize",
    "tokenize",
    "verify",
]
