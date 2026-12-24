"""Accept what a model read from an invoice only if code can confirm it.

A model gives a value and quotes the place it read it from. Code asks four things and calls no model:

1. Is the quote in the document, word for word?
2. Is the value in the quote?
3. Does its label name this field, in words from a short list? A delivery date is a real date, and still the wrong one.
4. Is it the only number, the only date with such a label? Do net and tax add up to the largest amount in the document?

A field that fails one of them goes to a person.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

FIELDS = ("number", "date", "net", "tax", "gross")
AMOUNTS = ("net", "tax", "gross")
MONTHS = {name: i for i, name in enumerate(("januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
                                           "september", "oktober", "november", "dezember"), 1)}
TOKEN = re.compile(r"[^\W_]+")
AMOUNT = re.compile(r"(?<![\d.,])-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?![\d,])")
DATE = re.compile(r"\b\d{1,2}\.\s?\d{1,2}\.\s?\d{4}\b|\b\d{1,2}\.\s?(?:" + "|".join(MONTHS) + r")\s+\d{4}\b", re.I)
BEFORE_AMOUNT = re.compile(r"(?:EUR|\W)*")
CELL = re.compile(r"[^\s|]+(?: [^\s|]+)*")  # two spaces or a bar end a cell of a table
NUMBER = re.compile(r"\b(?=[A-Z0-9/-]*\d)[A-Z0-9]+(?:[-/][A-Z0-9]+)*\b")
GOES_ON = re.compile(r"(?: ?[-/.] ?| )\d")  # 2026 / 1234
CODE = re.compile(r"[\w/-]*\d[\w/-]*")  # says nothing in a label
WORD = re.compile(r"[a-zäöüß]+")


@dataclass(frozen=True)
class Claim:
    value: str
    quote: str


# The words that may stand before a value. A list of the wrong ones would never be complete, so this is the list of the
# right ones, and any other word sends the field to a person. Three groups for each field:
#   1. names it if the rest of its cell is known: "Kunde: Seitz | Rechnungsdatum: 3.8.2026"
#   2. names it if the rest of the line is known: "Datum" can be the date of anything
#   3. says nothing either way
SALES_TAX, SUM = "ust mwst umsatzsteuer mehrwertsteuer", "summe betrag beträge gesamt eur euro "
LABELS = {
    "number": ("rechnungsnummer rechnungsnr", "rechnung rechnungs rg", "nr nummer"),
    "date": ("rechnungsdatum", "datum ausgestellt rechnung", "vom am den nr nummer rechnungs rechnungsnummer rechnungsnr"),
    "net": ("", "netto nettobetrag nettosumme zwischensumme", SUM + "warenwert"),
    "tax": ("", SALES_TAX, SUM + "zusammen zzgl zuzüglich darauf"),
    "gross": ("", "brutto bruttobetrag gesamt gesamtbetrag gesamtsumme rechnungsbetrag endbetrag zahlen",
              SUM + "inkl zu bis " + SALES_TAX)}


def check(document: str, claims: Mapping[str, Claim]) -> dict[str, list[str]]:
    """For every field the reasons to refuse it; an empty list means code confirmed it."""
    found = {field: _refusals(document, field, claims.get(field, Claim("", ""))) for field in FIELDS}
    if not any(found[field] for field in AMOUNTS):
        reasons = _doubts_about_the_sum(document, *(Decimal(canonical(field, claims[field].value) or 0) for field in AMOUNTS))
        found |= {field: reasons for field in AMOUNTS}  # one of them is wrong, and nobody knows which
    return found


def _doubts_about_the_sum(document: str, net: Decimal, tax: Decimal, gross: Decimal) -> list[str]:
    if net + tax != gross or not _is_sales_tax(net, tax):
        return [f"the amounts do not add up: {net} + {tax}, {gross}"]
    largest = max((abs(Decimal(canonical("gross", amount) or 0)) for amount in AMOUNT.findall(document)))
    return [f"the document has a larger amount: {largest}"] if largest > abs(gross) else []


def canonical(field: str, text: str) -> str | None:
    """A value in one notation, to compare it: 1.190,00 and 1190.00 are the same amount. None if it cannot be read."""
    if field == "number":
        return " ".join(text.upper().split()) or None
    return _date(text) if field == "date" else _amount(text)


def _refusals(document: str, field: str, claim: Claim) -> list[str]:
    if not claim.value.strip() or not claim.quote.strip():
        return ["missing"]
    value = canonical(field, claim.value)
    if value is None:
        return [f"the value cannot be read: {claim.value!r}"]
    places = list(_places(document, field, claim.quote))
    if not places:
        return ["the quote is not in the document"]
    labels = [label for start, end in places for at, label in _values(document, field, start, end) if at == value]
    if not labels:
        return ["the quote holds another value"]
    if not any(_names(field, label) for label in labels):
        return [f"the label does not say {field}: {' '.join(labels[0].line.lower().split())[-40:]!r}"]
    others = {at for at, label in _values(document, field, 0, len(document)) if at and _names(field, label)} - {value}
    if others and field not in AMOUNTS:
        return [f"the document has another {field} with such a label: {min(others)}"]
    return []


def _names(field: str, label: _Label) -> bool:
    own, general, neutral = (set(words.split()) for words in LABELS[field])

    def fits(text: str, names: set[str]) -> bool:
        words = set(WORD.findall(CODE.sub(" ", text.lower())))
        return bool(words & names) and words <= own | general | neutral

    return fits(label.cell, own) or fits(label.line, own | general)


def _places(document: str, field: str, quote: str) -> Iterator[tuple[int, int]]:
    """Every place where the words of ``quote`` stand one after the other in ``document``. In a table a value may be
    quoted together with the header of its column."""
    words = TOKEN.findall(quote.lower())
    tokens = list(TOKEN.finditer(document.lower()))
    texts = [token.group() for token in tokens]
    for i in range(len(texts) - len(words) + 1 if words else 0):
        if texts[i:i + len(words)] == words:
            yield tokens[i].start(), tokens[i + len(words) - 1].end()
    for cell in (cell for cells in _rows(document, field) for cell in cells if cell.header):
        if TOKEN.findall(f"{cell.header} {document[cell.start:cell.end]}".lower()) == words:
            yield cell.start, cell.end


@dataclass(frozen=True)
class _Cell:
    start: int
    end: int
    header: str  # empty without one


def _rows(document: str, field: str) -> Iterator[list[_Cell]]:
    """The cells of every line that holds a value of this kind, each with the header above it. A line without such a
    value may be the header of what follows, until an empty line or a line with another number of cells."""
    header: list[str] = []
    for line in re.finditer(r"^.*$", document, re.M):
        if not re.search(r"\w", line.group()):  # an empty line ends a table, a line of dashes does not
            header = header if line.group().strip() else []
            continue
        cells = list(CELL.finditer(document, line.start(), line.end()))
        if not _pattern(field).search(line.group()):
            header = [cell.group() for cell in cells]
            continue
        if len(cells) != len(header):
            header = []
        yield [_Cell(cell.start(), cell.end(), header[i] if header else "") for i, cell in enumerate(cells)]


@dataclass(frozen=True)
class _Label:
    line: str  # the words since the value before it
    cell: str  # those of them in its own cell; the header of the column belongs to both if nothing else stands there


def _values(document: str, field: str, start: int, end: int) -> Iterator[tuple[str | None, _Label]]:
    """Each value between ``start`` and ``end`` with its label."""
    for cells in _rows(document, field):
        dates = [date.span() for date in DATE.finditer(document, cells[0].start, cells[-1].end)]
        label_from = cells[0].start
        for match in _pattern(field).finditer(document, cells[0].start, cells[-1].end):
            if start <= match.start() and match.end() <= end:
                cell = [cell for cell in cells if cell.start <= match.start()][-1]
                above = cell.header if BEFORE_AMOUNT.fullmatch(document, cell.start, match.start()) else ""
                value = None if field == "number" and _is_part(document, match, dates) else canonical(field, match.group())
                yield value, _Label(*(f"{above} {document[at:match.start()]}" for at in (label_from, max(label_from, cell.start))))
            label_from = match.end()


def _is_part(document: str, number: re.Match[str], dates: list[tuple[int, int]]) -> bool:
    """Is it a piece of a date, or does the number go on, as in 2026 / 1234?"""
    goes_on = GOES_ON.match(document, number.end())
    return any(start <= number.start() < end for start, end in dates) or (
        bool(goes_on) and not any(start == goes_on.end() - 1 for start, _ in dates))


def _pattern(field: str) -> re.Pattern[str]:
    return {"number": NUMBER, "date": DATE}.get(field, AMOUNT)


def _amount(text: str) -> str | None:
    digits = re.sub(r"(?i)eur|€|\s", "", text)
    if not re.fullmatch(r"-?\d+(?:[.,]\d+)*", digits):
        return None
    head, mark, tail = max((digits.rpartition(sign) for sign in ".,"), key=lambda parts: len(parts[0]) if parts[1] else -1)
    if not mark or (len(tail) == 3 and "0" != head):  # 1.234 are twelve hundred, not one and a bit
        head, tail = digits, ""
    whole = re.sub(r"[.,]", "", head)
    if len(tail) > 2 or (mark and tail and mark in head) or len(set(re.findall(r"[.,]", head))) > 1:
        return None
    return str(Decimal(f"{whole}.{tail or 0}").quantize(Decimal("0.01")))


def _date(text: str) -> str | None:
    text = text.strip().lower()
    if match := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text):
        year, month, day = (int(part) for part in match.groups())
    elif match := re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})", text):
        day, month, year = (int(part) for part in match.groups())
    elif (match := re.fullmatch(r"(\d{1,2})\.\s?([a-zä]+)\s+(\d{4})", text)) and match.group(2) in MONTHS:
        day, month, year = int(match.group(1)), MONTHS[match.group(2)], int(match.group(3))
    else:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _is_sales_tax(net: Decimal, tax: Decimal) -> bool:
    """German rates are 0, 7 and 19 %, and one invoice can mix them. A cent per rate may be lost in rounding."""
    low, high = (_cents(abs(net) * rate / 100) for rate in (7, 19))
    return tax == 0 or low - Decimal("0.02") <= abs(tax) <= high + Decimal("0.02")


def _cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
