"""The invoice example: what a model reads is accepted only if code finds it, labelled, and the sum adds up."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "invoices"))

from check import FIELDS, Claim, canonical, check  # noqa: E402
from invoices import is_template, make, written  # noqa: E402
from run import claims_of, table  # noqa: E402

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
    ("gross", Claim("1.190,00", "Rechnungsbetrag 1.190,00 € dankend erhalten"), "not in the document"),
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


TABLE = """Rechnungs-Nr.   Kunden-Nr.   Datum        Lieferung
RE-2026-4839    KD-35132     03.08.2026   01.08.2026

Netto      USt      Brutto
1.000,00   190,00   1.190,00"""
ROW = "RE-2026-4839 KD-35132 03.08.2026 01.08.2026"
SUMS = "1.000,00 190,00 1.190,00"
READ = {"number": Claim("RE-2026-4839", ROW), "date": Claim("03.08.2026", ROW), "net": Claim("1.000,00", SUMS),
        "tax": Claim("190,00", SUMS), "gross": Claim("1.190,00", SUMS)}


def test_in_a_table_the_column_header_is_the_label() -> None:
    assert not any(check(TABLE, READ).values())


@pytest.mark.parametrize(("field", "value", "header"), [("number", "KD-35132", "kunden-nr."), ("date", "01.08.2026", "lieferung"),
                                                        ("net", "1.190,00", "brutto"), ("gross", "1.000,00", "netto")])
def test_a_value_from_the_wrong_column_is_refused(field: str, value: str, header: str) -> None:
    refused = check(TABLE, {**READ, field: Claim(value, READ[field].quote)})[field]
    assert "label" in refused[0] and header in refused[0]


def test_a_line_with_other_columns_or_with_values_of_its_own_is_not_a_header() -> None:
    assert "label" in check(TABLE.replace("Netto      USt      Brutto", "Netto      Brutto"), READ)["net"][0]
    assert "label" in check(TABLE.replace("Netto      USt      Brutto", "Netto 7,00      USt      Brutto"), READ)["net"][0]


RATES = """Rechnung RE-2026-4839 vom 03.08.2026

Satz    Netto      USt      Brutto
7 %     100,00     7,00     107,00
19 %    1.000,00   190,00   1.190,00
Summe   1.100,00   197,00   1.297,00"""
HEAD = "Rechnung RE-2026-4839 vom 03.08.2026"


def rates(row: str, net: str, tax: str, gross: str) -> dict[str, list[str]]:
    return check(RATES, {"number": Claim("RE-2026-4839", HEAD), "date": Claim("03.08.2026", HEAD), "net": Claim(net, row),
                         "tax": Claim(tax, row), "gross": Claim(gross, row)})


def test_the_header_holds_for_every_row_of_the_table() -> None:
    assert not any(rates("Summe 1.100,00 197,00 1.297,00", "1.100,00", "197,00", "1.297,00").values())


def test_one_rate_of_two_adds_up_and_is_still_not_the_total() -> None:
    found = rates("19 % 1.000,00 190,00 1.190,00", "1.000,00", "190,00", "1.190,00")
    assert all("larger" in found[field][0] for field in ("net", "tax", "gross"))


def test_a_label_on_the_line_above_counts() -> None:
    document = "Rechnungsnummer\nRE-2026-4839\nLieferdatum\n01.08.2026\nRechnungsdatum\n03.08.2026"
    claims = {"number": Claim("RE-2026-4839", "RE-2026-4839"), "date": Claim("03.08.2026", "03.08.2026")}
    assert check(document, claims)["number"] == check(document, claims)["date"] == []
    assert "lieferdatum" in check(document, {**claims, "date": Claim("01.08.2026", "01.08.2026")})["date"][0]


def test_a_quote_may_join_a_value_with_the_header_of_its_column() -> None:
    joined = {**READ, "net": Claim("1.000,00", "Netto 1.000,00"), "date": Claim("03.08.2026", "Datum   03.08.2026")}
    assert not any(check(TABLE, joined).values())
    assert check(TABLE, {**READ, "net": Claim("1.190,00", "Netto 1.190,00")})["net"] == ["the quote is not in the document"]


@pytest.mark.parametrize("table", [
    "Netto      USt      Brutto\n--------------------------\n1.000,00   190,00   1.190,00",
    "| Netto | USt | Brutto |\n|---|---|---|\n| 1.000,00 | 190,00 | 1.190,00 |",
    "Netto\tUSt\tBrutto\n€ 1.000,00\tEUR 190,00\t1.190,00 €"])
def test_tables_are_drawn_in_more_than_one_way(table: str) -> None:
    found = check(table, {"net": Claim("1.000,00", "1.000,00"), "tax": Claim("190,00", "190,00"), "gross": Claim("1.190,00", "1.190,00")})
    assert found["net"] == found["tax"] == found["gross"] == []


def test_the_line_above_is_no_header_for_a_line_with_its_own_label() -> None:
    document = "Kunde: Möbelhaus Schmidt\nRechnungsnummer: 26-73244\nLieferung an das Lager\nDatum: 03.08.2026"
    claims = {"number": Claim("26-73244", "Rechnungsnummer: 26-73244"), "date": Claim("03.08.2026", "Datum: 03.08.2026")}
    assert check(document, claims)["number"] == check(document, claims)["date"] == []


def test_in_a_table_with_named_rows_the_header_and_the_name_both_count() -> None:
    document = "Summen      Betrag\nNetto       1.000,00\nUSt         190,00\nBrutto      1.190,00"
    found = check(document, {"net": Claim("1.000,00", "Netto 1.000,00"), "tax": Claim("190,00", "USt 190,00"),
                             "gross": Claim("1.190,00", "Brutto 1.190,00")})
    assert found["net"] == found["tax"] == found["gross"] == []


@pytest.mark.parametrize(("tax", "gross", "accepted"), [
    ("0,00", "1.000,00", True), ("70,00", "1.070,00", True), ("190,00", "1.190,00", True), ("130,00", "1.130,00", True),
    ("30,00", "1.030,00", False), ("250,00", "1.250,00", False)])
def test_the_tax_has_to_be_possible_in_germany(tax: str, gross: str, accepted: bool) -> None:
    document = f"{HEAD}\nNetto 1.000,00\nUSt {tax}\nBrutto {gross}"
    found = check(document, {"number": Claim("RE-2026-4839", HEAD), "date": Claim("03.08.2026", HEAD),
                             "net": Claim("1.000,00", "Netto 1.000,00"), "tax": Claim(tax, f"USt {tax}"),
                             "gross": Claim(gross, f"Brutto {gross}")})
    assert (not any(found.values())) is accepted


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


TEMPLATE = "Rechnung {NUMMER} vom {DATUM}\nHobeln 1.200,00 EUR\nNetto {NETTO}\nUSt 19 % {STEUER}\nBrutto {BRUTTO}"


@pytest.mark.parametrize(("text", "kept"), [(TEMPLATE, True), (TEMPLATE.replace("{STEUER}", "12,00"), False),
                                            (TEMPLATE + "\n{KUNDE}", False), (TEMPLATE + "\n{BRUTTO}", True)])
def test_a_layout_is_kept_only_with_every_placeholder_and_no_other(text: str, kept: bool) -> None:
    assert is_template(text) is kept


@pytest.mark.parametrize("seed", range(1, 21))
def test_a_written_layout_is_filled_with_a_total_above_its_items(tmp_path: Path, seed: int) -> None:
    path = tmp_path / "layouts.json"
    path.write_text(json.dumps({"layouts": {"a joinery": TEMPLATE}}), encoding="utf-8")
    invoice = written(seed, path)
    assert "{" not in invoice.text and invoice == written(seed, path)
    assert Decimal(invoice.truth["net"]) >= 1200
    assert canonical("date", invoice.truth["date"]) == invoice.truth["date"]
    assert Decimal(invoice.truth["net"]) + Decimal(invoice.truth["tax"]) == Decimal(invoice.truth["gross"])


def test_the_table_counts_wrong_caught_missed_and_refused_for_nothing() -> None:
    invoice = make(2)  # a plain layout
    lines = {"number": "Rechnungsnummer: ", "date": "Rechnungsdatum: ", "net": "Nettobetrag: ", "tax": "USt 19 %: ", "gross": "Gesamtbetrag: "}
    quotes = {field: next(line for line in invoice.text.splitlines() if line.startswith(start)) for field, start in lines.items()}
    answer = {field: {"value": quote.split(": ")[1], "quote": quote} for field, quote in quotes.items()}
    wrong = {**answer, "date": {"value": "01.01.2026", "quote": quotes["date"]}, "number": {"value": answer["number"]["value"], "quote": "?!"}}
    assert table({2: answer}, "own").splitlines()[-1] == "| mine, in view while writing the check | 1 | 5 | 0 | 0 | 0 | 0 | 1 | 1 |"
    assert table({2: wrong}, "own").splitlines()[-1] == "| mine, in view while writing the check | 1 | 5 | 1 | 1 | 0 | 1 | 0 | 0 |"
    assert claims_of({}) == {field: Claim("", "") for field in FIELDS}
