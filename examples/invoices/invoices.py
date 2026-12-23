"""Invented German invoices with known answers.

Every company, number and amount is made up. Each invoice carries the traps that make reading one hard:
a customer number next to the invoice number, a delivery date next to the invoice date, a price with
cash discount below the total, a deposit already paid, two VAT rates.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

CENT = Decimal("0.01")
MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember")
SELLERS = ("Tischlerei Birkenau GmbH", "Elektro Sandmann e.K.", "Papierhaus Lindhorst", "Kältetechnik Overath GmbH",
           "Druckerei am Wall", "Malerbetrieb Kessler & Sohn", "Gärtnerei Moosbach", "IT-Service Falkenried GmbH")
BUYERS = ("Café Morgenrot", "Praxis Dr. Ahlers", "Hotel Seeblick", "Buchhandlung Seitenweise", "Kanzlei Brandt")
ITEMS = ("Montage vor Ort", "Material", "Anfahrt", "Wartung Quartal 3", "Beratung", "Kleinteile", "Lieferung",
         "Druck A4, 500 Stück", "Reparatur", "Pflanzen und Erde", "Software-Pflege", "Lampen, 12 Stück")


@dataclass(frozen=True)
class Invoice:
    seed: int
    layout: str
    text: str
    truth: dict[str, str]  # number, date (ISO), net, tax, gross (plain decimals)


def euros(amount: Decimal, dots: bool = True) -> str:
    text = f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", "." if dots else "")
    return text


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class _Facts:
    seller: str
    buyer: str
    number: str
    customer: str
    order: str
    day: int
    month: int
    delivery: str
    items: tuple[tuple[str, Decimal, int], ...]  # (what, net, VAT rate)
    deposit: Decimal

    def net(self, rate: int | None = None) -> Decimal:
        return sum((n for _, n, r in self.items if rate in (None, r)), Decimal(0))

    def tax(self, rate: int | None = None) -> Decimal:
        rates = sorted({r for _, _, r in self.items}) if rate is None else [rate]
        return sum((cents(self.net(r) * r / 100) for r in rates), Decimal(0))

    @property
    def gross(self) -> Decimal:
        return self.net() + self.tax()

    @property
    def rates(self) -> list[int]:
        return sorted({r for _, _, r in self.items}, reverse=True)


def _facts(rng: random.Random, mixed: bool) -> _Facts:
    count = rng.randint(2, 4)
    names = rng.sample(ITEMS, count)
    items = tuple((name, cents(Decimal(rng.randint(1500, 240000)) / 100), 7 if mixed and i == 0 else 19)
                  for i, name in enumerate(names))
    day, month = rng.randint(3, 28), rng.randint(1, 12)
    return _Facts(rng.choice(SELLERS), rng.choice(BUYERS), f"RE-2026-{rng.randint(1000, 9999)}",
                  f"KD-{rng.randint(10000, 99999)}", f"B{rng.randint(100000, 999999)}", day, month,
                  f"{day - rng.randint(1, 2):02d}.{month:02d}.2026", items, Decimal(rng.randint(1, 4) * 50))


def _rows(f: _Facts, dots: bool = True) -> list[str]:
    return [f"{i}  {name:<24} {rate} %  {euros(net, dots):>10} EUR" for i, (name, net, rate) in enumerate(f.items, 1)]


def _plain(f: _Facts) -> str:
    return "\n".join([f.seller, "", f"An: {f.buyer}", "", f"Rechnungsnummer: {f.number}", f"Kundennummer: {f.customer}",
                      f"Rechnungsdatum: {f.day:02d}.{f.month:02d}.2026", f"Lieferdatum: {f.delivery}", "", *_rows(f), "",
                      f"Nettobetrag: {euros(f.net())} EUR",
                      *[f"USt {r} %: {euros(f.tax(r))} EUR" for r in f.rates],
                      *([f"USt gesamt: {euros(f.tax())} EUR"] if len(f.rates) > 1 else []),
                      f"Gesamtbetrag: {euros(f.gross)} EUR", "", "Zahlbar innerhalb von 14 Tagen."])


def _discount(f: _Facts) -> str:
    reduced = cents(f.gross * Decimal("0.98"))
    return "\n".join([f"{f.seller} · {f.buyer}", f"Kunden-Nr. {f.customer}   Bestell-Nr. {f.order}",
                      f"RECHNUNG Nr. {f.number} vom {f.day}. {MONTHS[f.month - 1]} 2026", f"Leistungsdatum {f.delivery}", "",
                      *_rows(f), "", f"Summe netto {euros(f.net())} €",
                      *[f"zzgl. {r} % MwSt. {euros(f.tax(r))} €" for r in f.rates],
                      *([f"MwSt. gesamt {euros(f.tax())} €"] if len(f.rates) > 1 else []),
                      f"Rechnungsbetrag {euros(f.gross)} €", "",
                      f"Bei Zahlung in 10 Tagen 2 % Skonto, dann {euros(reduced)} €."])


def _deposit(f: _Facts) -> str:
    return "\n".join([f.seller, f"Rechnung {f.number}", f"Datum: {f.day:02d}.{f.month:02d}.2026 / Auftrag {f.order} vom {f.delivery}",
                      f"Kunde: {f.buyer} ({f.customer})", "", *_rows(f, dots=False), "",
                      f"Zwischensumme (netto)   {euros(f.net(), False)}",
                      *[f"Umsatzsteuer {r} %   {euros(f.tax(r), False)}" for r in f.rates],
                      *([f"Umsatzsteuer gesamt   {euros(f.tax(), False)}"] if len(f.rates) > 1 else []),
                      f"Bruttobetrag   {euros(f.gross, False)}", f"abzüglich Anzahlung   {euros(f.deposit, False)}",
                      f"noch zu zahlen   {euros(f.gross - f.deposit, False)}", "Alle Beträge in Euro."])


def _total_first(f: _Facts) -> str:
    due = min(f.day + 14, 28)
    return "\n".join([f"Rechnung an {f.buyer}", f"Zu zahlen bis {due:02d}.{f.month:02d}.2026: {euros(f.gross)} €",
                      f"Rechnungs-Nr.: {f.number} | Kunden-Nr.: {f.customer} | Bestellung: {f.order}",
                      f"Ausgestellt am {f.day}. {MONTHS[f.month - 1]} 2026, geliefert am {f.delivery}", "", *_rows(f), "",
                      f"Warenwert netto {euros(f.net())} €",
                      *[f"darauf {r} % USt. {euros(f.tax(r))} €" for r in f.rates],
                      *([f"USt. zusammen {euros(f.tax())} €"] if len(f.rates) > 1 else []),
                      f"Gesamtsumme inkl. USt. {euros(f.gross)} €", "", f.seller])


def _table(f: _Facts) -> str:
    return "\n".join([f"{f.seller}  |  Steuernummer 215/{f.order[1:5]}/0815", "", "Rechnungs-Nr.  Kunden-Nr.  Datum       Lieferung",
                      f"{f.number}   {f.customer}   {f.day:02d}.{f.month:02d}.2026  {f.delivery}", "", *_rows(f), "",
                      "Netto        USt          Brutto", f"{euros(f.net())}   {euros(f.tax())}   {euros(f.gross)}", "",
                      f"Vielen Dank, {f.buyer}!"])


KNOWN = {"plain": _plain, "discount": _discount, "deposit": _deposit}  # the check was written with these in view
NEW = {"total_first": _total_first, "table": _table}  # and measured on these as well, without a change afterwards


def make(seed: int, layouts: dict | None = None) -> Invoice:
    layouts = layouts or {**KNOWN, **NEW}
    rng = random.Random(seed)
    layout = sorted(layouts)[seed % len(layouts)]
    f = _facts(rng, mixed=rng.random() < 0.3)
    truth = {"number": f.number, "date": f"2026-{f.month:02d}-{f.day:02d}", "net": str(f.net()), "tax": str(f.tax()),
             "gross": str(f.gross)}
    return Invoice(seed, layout, layouts[layout](f), truth)


# ── layouts written by a model ──────────────────────────────────────────────────
PLACEHOLDERS = ("{NUMMER}", "{DATUM}", "{NETTO}", "{STEUER}", "{BRUTTO}")
LAYOUTS = Path(__file__).with_name("layouts")
PRINTED_AMOUNT = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})(?!\d)")


def is_template(text: str) -> bool:
    return all(text.count(name) >= 1 for name in PLACEHOLDERS) and not re.search(r"\{(?!(?:%s)\})" % "|".join(
        name.strip("{}") for name in PLACEHOLDERS), text)


def written(seed: int, path: Path) -> Invoice:
    """An invoice in a layout from ``path``. The items were made up with it, so the total has to be above all of them."""
    layouts = json.loads(path.read_text(encoding="utf-8"))["layouts"]
    rng = random.Random(seed)
    name = sorted(layouts)[seed % len(layouts)]
    items = sum(Decimal(f"{whole.replace('.', '')}.{part}") for whole, part in PRINTED_AMOUNT.findall(layouts[name]))
    net = cents(max(items, Decimal(300)) * Decimal(rng.randint(1000, 2500)) / 1000)
    tax = cents(net * 19 / 100)
    day, month = rng.randint(1, 28), rng.randint(1, 12)
    number = rng.choice(("RE-2026-{}", "2026/{}", "R{}", "26-{}")).format(rng.randint(10000, 99999))
    printed = rng.choice((f"{day:02d}.{month:02d}.2026", f"{day}. {MONTHS[month - 1]} 2026"))
    values = (number, printed, euros(net), euros(tax), euros(net + tax))
    text = layouts[name]
    for placeholder, value in zip(PLACEHOLDERS, values):
        text = text.replace(placeholder, value)
    return Invoice(seed, name, text, {"number": number, "date": f"2026-{month:02d}-{day:02d}", "net": str(net), "tax": str(tax),
                                      "gross": str(net + tax)})


if __name__ == "__main__":
    for number in range(1, 6):
        invoice = make(number)
        print(f"--- {invoice.layout}\n{invoice.text}\n{invoice.truth}\n")
