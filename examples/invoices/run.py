"""Let a local model read the invented invoices, check every field with code, and count both.

    python examples/invoices/run.py --model llama3.2:3b          # asks Ollama on this machine
    python examples/invoices/run.py --answers examples/invoices/answers/llama3.2-3b.json   # no model needed
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from check import FIELDS, Claim, canonical, check
from invoices import KNOWN, NEW, Invoice, make

OLLAMA = "http://127.0.0.1:11434/api/chat"
ANSWERS = Path(__file__).with_name("answers")
SEEDS = range(101, 161)
TIMEOUT_S = 600
TASK = """Du liest eine deutsche Rechnung und gibst fünf Felder zurück:
number = Rechnungsnummer, date = Rechnungsdatum, net = Summe netto, tax = Summe der Umsatzsteuer, gross = Gesamtbetrag mit Umsatzsteuer.
Zu jedem Feld gehören zwei Angaben: value ist der Wert, so wie er in der Rechnung steht. quote ist die ganze Zeile, in der er steht, Wort für Wort.
Rechne nichts aus und erfinde nichts.

Rechnung:
"""
CLAIM = {"type": "object", "properties": {"value": {"type": "string"}, "quote": {"type": "string"}}, "required": ["value", "quote"]}
SCHEMA = {"type": "object", "properties": {field: CLAIM for field in FIELDS}, "required": list(FIELDS)}


@dataclass(frozen=True)
class Tally:
    invoices: int = 0
    fields: int = 0
    wrong: int = 0
    caught: int = 0
    refused_right: int = 0
    confirmed: int = 0  # invoices with every field confirmed: no person needed
    confirmed_right: int = 0

    def add(self, invoice: Invoice, claims: dict[str, Claim]) -> Tally:
        refused = check(invoice.text, claims)
        right = {field: canonical(field, claims[field].value) == invoice.truth[field] for field in FIELDS}
        clean = not any(refused.values())
        return Tally(self.invoices + 1, self.fields + len(FIELDS), self.wrong + sum(not right[f] for f in FIELDS),
                     self.caught + sum(not right[f] and bool(refused[f]) for f in FIELDS),
                     self.refused_right + sum(right[f] and bool(refused[f]) for f in FIELDS),
                     self.confirmed + clean, self.confirmed_right + (clean and all(right.values())))


def ask(model: str, invoice: Invoice) -> dict[str, dict[str, str]]:
    body = {"model": model, "stream": False, "think": False, "format": SCHEMA, "options": {"temperature": 0, "seed": 1},
            "messages": [{"role": "user", "content": TASK + invoice.text}]}
    request = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.loads(json.load(response)["message"]["content"])


def claims_of(answer: dict) -> dict[str, Claim]:
    parts = {field: answer.get(field) or {} for field in FIELDS}
    return {field: Claim(str(part.get("value", "")), str(part.get("quote", ""))) for field, part in parts.items()}


def table(answers: dict[int, dict], layouts: dict | None = None) -> str:
    groups = {"all": Tally(), "seen while writing the check": Tally(), "new to the check": Tally()}
    for seed, answer in answers.items():
        invoice = make(seed, layouts)
        kind = "seen while writing the check" if invoice.layout in KNOWN else "new to the check"
        for name in ("all", kind):
            groups[name] = groups[name].add(invoice, claims_of(answer))
    rows = ["| layouts | invoices | fields | read wrong | caught | missed | right but refused | invoices confirmed | of these all right |",
            "|---|---|---|---|---|---|---|---|---|"]
    rows += [f"| {name} | {t.invoices} | {t.fields} | {t.wrong} | {t.caught} | {t.wrong - t.caught} | {t.refused_right} "
             f"| {t.confirmed} | {t.confirmed_right} |" for name, t in groups.items() if t.invoices]
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="llama3.2:3b")
    parser.add_argument("--answers", type=Path, help="count the answers of an earlier run instead of asking a model")
    parser.add_argument("--first", type=int, default=SEEDS.start)
    parser.add_argument("--count", type=int, default=len(SEEDS))
    parser.add_argument("--known", action="store_true", help="only the layouts the check was written with")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    layouts = KNOWN if args.known else {**KNOWN, **NEW}
    if args.answers:
        saved = json.loads(args.answers.read_text(encoding="utf-8"))
        print(f"{saved['model']}, {saved['seconds']:.0f} s\n\n" + table({int(k): v for k, v in saved["answers"].items()}, layouts))
        return
    started, answers = time.monotonic(), {}
    for seed in range(args.first, args.first + args.count):
        answers[seed] = ask(args.model, make(seed, layouts))
        print(f"\r{len(answers)} of {args.count}", end="", flush=True)
    seconds = time.monotonic() - started
    out = args.out or ANSWERS / f"{args.model.replace(':', '-').replace('/', '-')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"model": args.model, "seconds": round(seconds, 1), "answers": answers}, ensure_ascii=False,
                              indent=1), encoding="utf-8")
    print(f"\r{args.model}, {seconds:.0f} s, answers in {out}\n\n{table(answers, layouts)}")


if __name__ == "__main__":
    main()
