"""The invoice example: what a model reads is accepted only if code finds it, labelled, and the sum adds up."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "invoices"))

from check import FIELDS, Claim, canonical, check  # noqa: E402
from invoices import make  # noqa: E402

DOCUMENT = """Druckerei am Wall · Café Morgenrot
Kunden-Nr. KD-73944   Bestell-Nr. B129724
RECHNUNG Nr. RE-2026-2537 vom 17. August 2026
Leistungsdatum 15.08.2026

1  Beratung        19 %    1.000,00 EUR

Summe netto 1.000,00 €
zzgl. 19 % MwSt. 190,00 €
Rechnungsbetrag 1.190,00 €

Bei Zahlung in 10 Tagen 2 % Skonto, dann 1.166,20 €."""

RIGHT = {
    "number": Claim("RE-2026-2537", "RECHNUNG Nr. RE-2026-2537 vom 17. August 2026"),
    "date": Claim("17.08.2026", "RECHNUNG Nr. RE-2026-2537 vom 17. August 2026"),
    "net": Claim("1.000,00", "Summe netto 1.000,00 €"),
    "tax": Claim("190.00", "zzgl. 19 % MwSt. 190,00 €"),
    "gross": Claim("1190,00 EUR", "Rechnungsbetrag 1.190,00 €"),
}


def reasons(**changed: Claim) -> dict[str, list[str]]:
    return {field: found for field, found in check(DOCUMENT, {**RIGHT, **changed}).items() if found}


def test_what_is_in_the_document_with_its_label_and_adds_up_is_accepted() -> None:
    assert reasons() == {}


@pytest.mark.parametrize(("field", "claim", "reason"), [
    ("gross", Claim("1.190,00", "Gesamtbetrag 1.190,00 €"), "not in the document"),
    ("gross", Claim("1.910,00", "Rechnungsbetrag 1.190,00 €"), "another value"),
    ("gross", Claim("1.166,20", "Bei Zahlung in 10 Tagen 2 % Skonto, dann 1.166,20 €."), "label"),
    ("number", Claim("KD-73944", "Kunden-Nr. KD-73944"), "label"),
    ("number", Claim("B129724", "Kunden-Nr. KD-73944   Bestell-Nr. B129724"), "label"),
    ("date", Claim("15.08.2026", "Leistungsdatum 15.08.2026"), "label"),
    ("date", Claim("2026-17-08", "RECHNUNG Nr. RE-2026-2537 vom 17. August 2026"), "cannot be read"),
    ("net", Claim("", ""), "missing"),
])
def test_a_wrong_reading_is_refused_and_says_why(field: str, claim: Claim, reason: str) -> None:
    assert any(reason in text for text in reasons(**{field: claim})[field])


def test_the_item_with_the_same_amount_does_not_hide_the_labelled_line() -> None:
    assert reasons(net=Claim("1000.00", "1.000,00")) == {}
    assert "label" in reasons(net=Claim("1000.00", "Beratung 19 % 1.000,00 EUR"))["net"][0]


def test_amounts_that_do_not_add_up_are_all_refused_because_nobody_knows_which_one_is_wrong() -> None:
    document = DOCUMENT.replace("MwSt. 190,00", "MwSt. 109,00")
    found = check(document, {**RIGHT, "tax": Claim("109,00", "zzgl. 19 % MwSt. 109,00 €")})
    assert [field for field in FIELDS if found[field]] == ["net", "tax", "gross"]


def test_a_missing_field_is_refused_and_nothing_else() -> None:
    claims = {field: claim for field, claim in RIGHT.items() if field != "date"}
    assert [field for field, found in check(DOCUMENT, claims).items() if found] == ["date"]


@pytest.mark.parametrize(("text", "value"), [
    ("3.166,70", "3166.70"), ("3,166.70", "3166.70"), ("3166.7", "3166.70"), ("3166,70 €", "3166.70"),
    ("1.234", "1234.00"), ("-12,50", "-12.50"), ("0,99", "0.99"), ("viel", None), ("", None), ("1.2.3,4,5", None)])
def test_amounts_are_read_in_german_and_english_notation(text: str, value: str | None) -> None:
    assert canonical("net", text) == value


@pytest.mark.parametrize(("text", "value"), [
    ("17. August 2026", "2026-08-17"), ("17.8.2026", "2026-08-17"), ("2026-08-17", "2026-08-17"),
    ("31.02.2026", None), ("August 2026", None)])
def test_dates_are_read_in_three_notations(text: str, value: str | None) -> None:
    assert canonical("date", text) == value


@pytest.mark.parametrize("seed", range(1, 41))
def test_the_invented_invoices_add_up_and_are_the_same_every_time(seed: int) -> None:
    invoice = make(seed)
    assert invoice == make(seed)
    assert Decimal(invoice.truth["net"]) + Decimal(invoice.truth["tax"]) == Decimal(invoice.truth["gross"])
    assert invoice.truth["number"] in invoice.text
