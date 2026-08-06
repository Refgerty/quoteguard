import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from quoteguard import (  # noqa: E402
    Transcript,
    Verdict,
    extract_quotes,
    normalize,
    tokenize,
    verify,
)

CALL = Transcript.from_turns(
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


def only(judge_text, **kwargs):
    report = verify(judge_text, CALL, **kwargs)
    assert len(report.findings) == 1, f"expected one quote, got {len(report.findings)}"
    return report.findings[0]


# --- the five verdicts -------------------------------------------------------


def test_verbatim_passes():
    finding = only('Der Kunde sagt: "Danke, ebenfalls."', claimed_speaker="customer")
    assert finding.verdict is Verdict.VERBATIM
    assert finding.passes
    assert finding.score == pytest.approx(1.0)


def test_fabricated_quote_is_caught():
    finding = only('Der Kunde bestaetigt: "Ja, das nehme ich gerne."')
    assert finding.verdict is Verdict.FABRICATED
    assert not finding.passes


def test_wrong_speaker_is_caught():
    """The words are real. The person who said them is not the one cited."""
    finding = only(
        'Der Kunde sagt: "Das Set kostet neunundsiebzig Euro inklusive Versand."',
        claimed_speaker="customer",
    )
    assert finding.verdict is Verdict.WRONG_SPEAKER
    assert finding.speakers == ["agent"]


def test_splice_is_caught():
    """Both halves exist, six turns apart, joined into a sentence nobody said."""
    finding = only('Der Kunde: "Ja bitte, ich habe genug davon zu Hause."')
    assert finding.verdict is Verdict.SPLICED
    assert finding.fragments >= 2


def test_paraphrase_is_flagged_not_passed():
    finding = only('Der Kunde: "Ich habe eigentlich genug davon im Haus."')
    assert finding.verdict is Verdict.PARAPHRASE
    assert not finding.passes


def test_splice_beats_paraphrase_when_it_explains_more():
    """A splice leaves a decent partial match; it must not be filed as wording drift."""
    spliced = only('Der Kunde: "Ja bitte, ich habe genug davon zu Hause."')
    assert spliced.verdict is Verdict.SPLICED
    assert spliced.score > 0.75, "the contiguous score alone would have looked acceptable"


# --- attribution -------------------------------------------------------------


def test_no_claimed_speaker_means_no_attribution_check():
    finding = only('Zitat: "Das Set kostet neunundsiebzig Euro inklusive Versand."')
    assert finding.verdict is Verdict.VERBATIM


def test_correct_speaker_still_passes():
    finding = only(
        'Die Agentin sagt: "Das Set kostet neunundsiebzig Euro inklusive Versand."',
        claimed_speaker="agent",
    )
    assert finding.verdict is Verdict.VERBATIM


def test_speakers_are_reported_for_every_match():
    finding = only('Der Kunde sagt: "Danke, ebenfalls."', claimed_speaker="customer")
    assert finding.speakers == ["customer"]


# --- report ------------------------------------------------------------------


def test_report_separates_problems_from_passes():
    judge = (
        'Erstens: "Danke, ebenfalls." '
        'Zweitens: "Ja, das nehme ich gerne." '
        'Drittens: "Meine Tochter regelt so etwas fuer mich."'
    )
    report = verify(judge, CALL, claimed_speaker="customer")
    assert len(report.findings) == 3
    assert len(report.problems) == 1
    assert not report.ok


def test_report_is_ok_when_every_quote_checks_out():
    judge = 'Der Kunde: "Danke, ebenfalls." Und: "Meine Tochter regelt so etwas fuer mich."'
    report = verify(judge, CALL, claimed_speaker="customer")
    assert report.ok
    assert report.problems == []


def test_answer_without_quotes_is_vacuously_ok():
    report = verify("Der Kunde hat abgelehnt.", CALL)
    assert report.findings == []
    assert report.ok


def test_json_round_trips():
    import json

    report = verify('Der Kunde: "Ja, das nehme ich gerne."', CALL)
    data = json.loads(report.to_json())
    assert data["ok"] is False
    assert data["findings"][0]["verdict"] == "FABRICATED"
    assert data["counts"]["FABRICATED"] == 1


# --- quote extraction --------------------------------------------------------


def test_extracts_german_and_ascii_quote_styles():
    text = 'Er sagte „guten Tag hier“ und sie sagte "auf Wiedersehen jetzt".'
    quotes = [q.text for q in extract_quotes(text)]
    assert "guten Tag hier" in quotes
    assert "auf Wiedersehen jetzt" in quotes


def test_extracts_guillemets():
    quotes = [q.text for q in extract_quotes("Zitat: «ich habe genug davon»")]
    assert quotes == ["ich habe genug davon"]


def test_apostrophe_inside_a_word_is_not_a_quote():
    quotes = extract_quotes("The customer's answer was clear and short")
    assert quotes == []


def test_single_word_quotes_are_ignored():
    """A one-word quote matches half a transcript by chance."""
    assert extract_quotes('Der Kunde sagte "Neh."') == []


def test_unterminated_quote_is_ignored():
    assert extract_quotes('Er sagte "das ist der Anfang') == []


def test_quote_offsets_point_into_the_source_text():
    text = 'Beleg: "Danke, ebenfalls." Ende.'
    quote = extract_quotes(text)[0]
    assert text[quote.start] == '"'
    assert text[quote.start : quote.end] == '"Danke, ebenfalls."'


# --- normalisation -----------------------------------------------------------


def test_normalize_folds_case_and_whitespace():
    assert normalize("  Ja   BITTE  ") == "ja bitte"


def test_normalize_unifies_dash_widths():
    assert normalize("A—B") == normalize("A-B")


def test_tokenize_drops_punctuation_keeps_hyphenated_words():
    assert tokenize("Ja, bitte! E-Mail?") == ["ja", "bitte", "e-mail"]


def test_tokenizer_does_not_stem():
    """Stemming would make a paraphrase indistinguishable from a real quote."""
    assert tokenize("Haus") != tokenize("Hause")


# --- transcript --------------------------------------------------------------


def test_transcript_tracks_speaker_per_token():
    transcript = Transcript.from_turns([("a", "eins zwei"), ("b", "drei")])
    assert transcript.token_speaker == ["a", "a", "b"]


def test_speakers_in_span_covers_turn_boundaries():
    transcript = Transcript.from_turns([("a", "eins zwei"), ("b", "drei vier")])
    assert transcript.speakers_in(1, 3) == ["a", "b"]


def test_transcript_speaker_order_is_stable():
    assert CALL.speakers == ["agent", "customer"]


# --- thresholds are honoured -------------------------------------------------


def test_strict_paraphrase_threshold_turns_drift_into_fabrication():
    judge = 'Der Kunde: "Ich habe eigentlich genug davon im Haus."'
    lenient = verify(judge, CALL).findings[0]
    strict = verify(judge, CALL, paraphrase_threshold=0.99).findings[0]
    assert lenient.verdict is Verdict.PARAPHRASE
    assert strict.verdict is Verdict.FABRICATED


def test_large_splice_gap_disables_splice_detection():
    judge = 'Der Kunde: "Ja bitte, ich habe genug davon zu Hause."'
    assert verify(judge, CALL).findings[0].verdict is Verdict.SPLICED
    relaxed = verify(judge, CALL, splice_gap=10_000).findings[0]
    assert relaxed.verdict is not Verdict.SPLICED


# --- edges -------------------------------------------------------------------


def test_empty_transcript_makes_everything_fabricated():
    finding = verify('Zitat: "irgendein Satz hier"', Transcript.from_turns([])).findings[0]
    assert finding.verdict is Verdict.FABRICATED


def test_quote_longer_than_the_transcript():
    tiny = Transcript.from_turns([("a", "ja")])
    finding = verify('Zitat: "ja bitte sehr gerne doch"', tiny).findings[0]
    assert finding.verdict is Verdict.FABRICATED


# --- command line ------------------------------------------------------------

import json as _json  # noqa: E402

from quoteguard.__main__ import load_transcript, main  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_cli_exits_nonzero_when_a_quote_fails(capsys):
    code = main([
        "--transcript", str(EXAMPLES / "call.json"),
        "--judge", str(EXAMPLES / "judge_answer.txt"),
        "--speaker", "customer",
    ])
    assert code == 1
    out = capsys.readouterr().out
    assert "FABRICATED" in out and "WRONG_SPEAKER" in out and "SPLICED" in out


def test_cli_json_is_parseable(capsys):
    main([
        "--transcript", str(EXAMPLES / "call.json"),
        "--judge", str(EXAMPLES / "judge_answer.txt"),
        "--speaker", "customer",
        "--json",
    ])
    data = _json.loads(capsys.readouterr().out)
    assert data["quotes"] == 5
    assert data["counts"]["WRONG_SPEAKER"] == 1


def test_cli_quiet_hides_passing_quotes(capsys):
    main([
        "--transcript", str(EXAMPLES / "call.json"),
        "--judge", str(EXAMPLES / "judge_answer.txt"),
        "--speaker", "customer",
        "--quiet",
    ])
    assert "VERBATIM" not in capsys.readouterr().out


def test_cli_accepts_pair_style_transcripts(tmp_path):
    path = tmp_path / "pairs.json"
    path.write_text(_json.dumps([["agent", "eins zwei"], ["customer", "drei vier"]]), "utf-8")
    transcript = load_transcript(path)
    assert transcript.token_speaker == ["agent", "agent", "customer", "customer"]


def test_cli_rejects_a_turn_without_text(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text(_json.dumps([{"speaker": "agent"}]), "utf-8")
    with pytest.raises(SystemExit):
        load_transcript(path)
