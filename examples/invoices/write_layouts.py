"""Let a model write invoice layouts, so that the check is measured on some its author did not think of.

Nobody picks: per trade the first text that has every placeholder is kept.

    python examples/invoices/write_layouts.py --model gemma4:12b --form table
"""

from __future__ import annotations

import argparse
import json

from invoices import LAYOUTS, PLACEHOLDERS, is_template
from run import chat

TRIES = 5
PLAIN = ("eine Tischlerei", "ein Online-Shop für Fahrradteile", "ein Hotel mit Tagungsräumen", "eine Softwarefirma",
          "eine Spedition", "eine Steuerkanzlei", "eine Autowerkstatt", "ein Großhandel für Verpackungen",
          "eine Gebäudereinigung", "eine Fotografin")
TABLE = ("ein Elektriker", "ein Buchverlag", "ein Catering-Service", "ein Ingenieurbüro", "ein Landschaftsgärtner",
         "ein Sanitätshaus", "eine Druckerei", "ein IT-Dienstleister", "ein Weinhandel", "ein Verleih für Baumaschinen")
IN_TABLES = """Rechnungsnummer, Rechnungsdatum und Kundennummer stehen in einer Tabelle mit Spaltenüberschriften,
die Summen am Ende auch: oben die Namen der Spalten, darunter die Werte.
"""
TRAPS = ("ein Dachdecker", "eine Werbeagentur", "ein Autohaus", "ein Reinigungsdienst für Praxen", "ein Schlüsseldienst",
         "ein Veranstaltungstechniker", "eine Baumschule", "ein Übersetzungsbüro", "ein Küchenstudio", "ein Fitnessstudio")
WITH_TRAPS = """Im Text stehen außerdem Angaben, die man leicht verwechselt, mindestens vier davon: ein Angebot oder ein Vertrag
mit Nummer und Datum, eine frühere Rechnung mit Nummer und Datum, ein Leistungszeitraum, eine Anzahlung mit Datum und Betrag,
Skonto mit Datum und Betrag, Positionen mit eigenem Datum, ein Kassenzeichen, eine Projektnummer.
"""
FORMS = {"plain": (PLAIN, ""), "table": (TABLE, IN_TABLES), "traps": (TRAPS, WITH_TRAPS)}
TASK = """Schreibe den Text einer deutschen Rechnung, so wie er aussieht, wenn man ihn aus einem PDF kopiert.
Die Rechnung schreibt {trade}. Der Aufbau soll typisch für diese Branche sein.
{form}Erfinde Firma, Kunde, Kundennummer, Bestellung, Lieferdatum, Zahlungsziel und Positionen mit Preisen und 19 % Umsatzsteuer.
Nur diese fünf Angaben erfindest du nicht, dort steht genau der Platzhalter:
{{NUMMER}} für die Rechnungsnummer, {{DATUM}} für das Rechnungsdatum, {{NETTO}} für die Summe netto,
{{STEUER}} für die Umsatzsteuer, {{BRUTTO}} für den Gesamtbetrag.
Antworte nur mit dem Text der Rechnung."""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--form", choices=FORMS, default="plain")
    args = parser.parse_args()
    trades, form = FORMS[args.form]
    layouts = {}
    for trade in trades:
        task = TASK.format(trade=trade, form=form)
        texts = (chat(args.model, task, seed=seed, temperature=0.8) for seed in range(1, TRIES + 1))
        text = next((text for text in texts if is_template(text)), None)
        layouts |= {trade: text} if text else {}
        print(f"{trade}: {'kept' if text else 'no text had all of ' + ', '.join(PLACEHOLDERS)}", flush=True)
    out = LAYOUTS / f"{args.form}.json"
    out.write_text(json.dumps({"model": args.model, "layouts": layouts}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(layouts)} of {len(trades)} layouts in {out}")


if __name__ == "__main__":
    main()
