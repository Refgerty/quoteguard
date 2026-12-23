"""Let a local model read the invented invoices, check every field with code, and count both.

    python examples/invoices/run.py --model llama3.2:3b          # asks Ollama on this machine
    python examples/invoices/run.py --answers examples/invoices/answers/llama3.2-3b.json   # no model needed
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from check import FIELDS, Claim, canonical, check
from invoices import KNOWN, LAYOUTS, Invoice, make, written

OLLAMA = "http://127.0.0.1:11434/api/chat"
ANSWERS = Path(__file__).with_name("answers")
SEEDS = range(101, 161)
SETS: dict[str, Callable[[int], Invoice]] = {"own": make, "plain": partial(written, path=LAYOUTS / "plain.json"),
                                             "table": partial(written, path=LAYOUTS / "table.json")}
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


def chat(model: str, task: str, seed: int = 1, temperature: float = 0, schema: dict | None = None) -> str:
    body = {"model": model, "stream": False, "think": False, "options": {"temperature": temperature, "seed": seed},
            "messages": [{"role": "user", "content": task}], **({"format": schema} if schema else {})}
    request = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.load(response)["message"]["content"]


def ask(model: str, invoice: Invoice) -> dict[str, dict[str, str]]:
    return json.loads(chat(model, TASK + invoice.text, schema=SCHEMA))


def claims_of(answer: dict) -> dict[str, Claim]:
    parts = {field: answer.get(field) or {} for field in FIELDS}
    return {field: Claim(str(part.get("value", "")), str(part.get("quote", ""))) for field, part in parts.items()}


def table(answers: dict[int, dict], name_of_set: str) -> str:
    groups: dict[str, Tally] = {}
    for seed, answer in answers.items():
        invoice = SETS[name_of_set](seed)
        kind = _kind(name_of_set, invoice)
        groups[kind] = groups.get(kind, Tally()).add(invoice, claims_of(answer))
    rows = ["| layouts | invoices | fields | read wrong | caught | missed | right but refused | invoices confirmed | of these all right |",
            "|---|---|---|---|---|---|---|---|---|"]
    return "\n".join(rows + [f"| {name} | {t.invoices} | {t.fields} | {t.wrong} | {t.caught} | {t.wrong - t.caught} "
                             f"| {t.refused_right} | {t.confirmed} | {t.confirmed_right} |" for name, t in sorted(groups.items())])


def _kind(name_of_set: str, invoice: Invoice) -> str:
    if name_of_set != "own":
        return {"plain": "by a model", "table": "by a model, with tables"}[name_of_set]
    return "mine, in view while writing the check" if invoice.layout in KNOWN else "mine, only measured"


def count(path: Path) -> str:
    saved = json.loads(path.read_text(encoding="utf-8"))
    return table({int(seed): answer for seed, answer in saved["answers"].items()}, saved["set"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="llama3.2:3b")
    parser.add_argument("--set", choices=SETS, default="own", help="my own five layouts, or ten a model wrote")
    parser.add_argument("--answers", type=Path, nargs="+", help="count the answers of earlier runs instead of asking a model")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.answers:
        print("\n\n".join(f"{path.stem}\n\n{count(path)}" for path in args.answers))
        return
    started, answers = time.monotonic(), {}
    for seed in SEEDS:
        answers[seed] = ask(args.model, SETS[args.set](seed))
        print(f"\r{len(answers)} of {len(SEEDS)}", end="", flush=True)
    seconds = round(time.monotonic() - started, 1)
    out = args.out or ANSWERS / f"{re.sub('[:/]', '-', args.model)}-{args.set}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    saved = {"model": args.model, "set": args.set, "seconds": seconds, "answers": answers}
    out.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\r{args.model}, {seconds:.0f} s, answers in {out}\n\n{count(out)}")


if __name__ == "__main__":
    main()
