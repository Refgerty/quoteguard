"""Accept what a model read from an invoice only if code can confirm it.

A model gives a value and quotes the place it read it from. Code asks four things and calls no model:

1. Is the quote in the document, word for word?
2. Is the value in the quote?
3. Does its label name this field? A delivery date is a real date, and still the wrong one.
4. Do the amounts add up, and is each the largest with its label? One tax rate of two adds up as well.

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
SALES_TAX = r"\b(?:ust|mwst|umsatzsteuer|mehrwertsteuer)\b"

# What the words before a value say about it: they must name the field and nothing that is easily taken for it.
NAMES = {"number": r"rechnung|\brg\b|beleg", "date": r"datum|\bvom\b|\bam\b|\bden\b", "net": r"netto|zwischensumme",
         "tax": SALES_TAX, "gross": r"brutto|gesamt|rechnungsbetrag|endbetrag|zu zahlen"}
OTHERS = {"number": r"kunde|bestell|auftrag|steuer|liefer", "date": r"liefer|leistung|bestell|auftrag|fällig|zahl|\bbis\b",
          "net": r"brutto|inkl", "tax": r"netto|brutto|inkl",
          "gross": r"netto|skonto|anzahlung|\bnoch\b|\brest|(?<!inkl\. )(?<!inkl )" + SALES_TAX}


@dataclass(frozen=True)
class Claim:
    value: str
    quote: str


def check(document: str, claims: Mapping[str, Claim]) -> dict[str, list[str]]:
    """For every field the reasons to refuse it; an empty list means code confirmed it."""
    found = {field: _refusals(document, field, claims.get(field, Claim("", ""))) for field in FIELDS}
    if not any(found[field] for field in AMOUNTS):
        net, tax, gross = (Decimal(canonical(field, claims[field].value) or 0) for field in AMOUNTS)
        if net + tax != gross or not _is_sales_tax(net, tax):
            for field in AMOUNTS:  # one of them is wrong, and nobody knows which
                found[field].append(f"the amounts do not add up: {net} + {tax}, {gross}")
    return found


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
        return [f"the label does not say {field}: {' '.join(labels[0].split())[-40:]!r}"]
    if field in AMOUNTS:
        amounts = [Decimal(at) for at, label in _values(document, field, 0, len(document)) if at and _names(field, label)]
        if (largest := max(amounts, key=abs)) != Decimal(value):
            return [f"the document has a larger amount with this label: {largest}"]
    return []


def _names(field: str, label: str) -> bool:
    return bool(re.search(NAMES[field], label)) and not re.search(OTHERS[field], label)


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
    value may be the header of what follows, as long as the number of cells stays the same."""
    header: list[str] = []
    for line in re.finditer(r"[^\n]*\w[^\n]*", document):  # a line of dashes is no line
        cells = list(CELL.finditer(document, line.start(), line.end()))
        if not _pattern(field).search(line.group()):
            header = [cell.group() for cell in cells]
            continue
        if len(cells) != len(header):
            header = []
        yield [_Cell(cell.start(), cell.end(), header[i] if header else "") for i, cell in enumerate(cells)]


def _values(document: str, field: str, start: int, end: int) -> Iterator[tuple[str | None, str]]:
    """Each value between ``start`` and ``end`` with its label: the words of its line since the value before it, and the
    header of its column when nothing else stands in its cell."""
    for cells in _rows(document, field):
        label_from = cells[0].start
        for match in _pattern(field).finditer(document, cells[0].start, cells[-1].end):
            if start <= match.start() and match.end() <= end:
                cell = [cell for cell in cells if cell.start <= match.start()][-1]
                above = cell.header if BEFORE_AMOUNT.fullmatch(document, cell.start, match.start()) else ""
                yield canonical(field, match.group()), f"{above} {document[label_from:match.start()]}".lower()
            label_from = match.end()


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
