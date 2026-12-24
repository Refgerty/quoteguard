"""Put every other value of an invoice in the place of the right one, and count what the check lets through.

Models make few mistakes, so their answers say little about the check. This asks it about all the mistakes there are:
every number and every date of the document as the invoice number and the invoice date, and every three amounts that add
up as net, tax and gross. Each comes with a quote that is really there, once the whole line, once the value alone.

    python examples/invoices/wrong_values.py          # no model needed; exit code 1 if anything gets through
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from decimal import Decimal
from itertools import product

from check import AMOUNTS, FIELDS, Claim, canonical, check
from invoices import Invoice
from run import SEEDS, SETS

# Wider than the patterns of the check on purpose: a value it does not see at all has to be tried as well.
PATTERNS = {"number": (r"\w[\w./-]*\d[\w/-]*", r"\d+"), "date": (r"\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}", r"\d{1,2}\.\s?[^\W\d]+\s+\d{4}")}
ANY_AMOUNT = (r"\d[\d.]*,\d{2}",)


def values(text: str, field: str) -> dict[str | None, set[Claim]]:
    """Every value of this kind in the document with its two quotes."""
    found: dict[str | None, set[Claim]] = {}
    for match in (match for pattern in PATTERNS.get(field, ANY_AMOUNT) for match in re.finditer(pattern, text)):
        line = text[text.rfind("\n", 0, match.start()) + 1:].split("\n", 1)[0]
        claims = {Claim(match.group(), line), Claim(match.group(), match.group())}
        found = {**found, (value := canonical(field, match.group())): found.get(value, set()) | claims}
    return found


def wrong_claims(invoice: Invoice) -> Iterator[dict[str, Claim]]:
    for field in ("number", "date"):
        yield from ({field: claim} for value, claims in values(invoice.text, field).items() if value != invoice.truth[field]
                    for claim in claims)
    amounts = {Decimal(value): claims for value, claims in values(invoice.text, "net").items() if value}
    for net, tax in product(amounts, amounts):
        if net + tax in amounts and [str(net), str(tax), str(net + tax)] != [invoice.truth[field] for field in AMOUNTS]:
            yield from (dict(zip(AMOUNTS, claims)) for claims in product(amounts[net], amounts[tax], amounts[net + tax]))


def let_through(invoice: Invoice) -> tuple[int, list[dict[str, Claim]]]:
    """How many wrong readings there are, and those of them that the check confirms."""
    tried = list(wrong_claims(invoice))
    return len(tried), [claims for claims in tried if not any(check(invoice.text, claims)[field] for field in claims)]


def refused(invoice: Invoice) -> list[str]:
    """The fields that go to a person although the value is right and its whole line is quoted."""
    right = {}
    for field in FIELDS:
        claims = sorted(values(invoice.text, field)[invoice.truth[field]], key=lambda claim: -len(claim.quote))
        right[field] = next((claim for claim in claims if not check(invoice.text, {field: claim})[field]), claims[0])
    return [field for field, reasons in check(invoice.text, right).items() if reasons]


def main() -> int:
    holes = 0
    print("| layouts | wrong readings | let through | right readings | refused |\n|---|---|---|---|---|")
    for name, make in SETS.items():
        invoices = [make(seed) for seed in SEEDS]
        results = [let_through(invoice) for invoice in invoices]
        holes += sum(len(passed) for _, passed in results)
        print(f"| {name} | {sum(tried for tried, _ in results)} | {sum(len(passed) for _, passed in results)} "
              f"| {len(invoices) * len(FIELDS)} | {sum(len(refused(invoice)) for invoice in invoices)} |", flush=True)
        for invoice, (_, passed) in zip(invoices, results):
            for claims in passed[:3]:
                print(f"    {invoice.seed} {invoice.layout}: {claims}")
    return min(holes, 1)


if __name__ == "__main__":
    sys.exit(main())
