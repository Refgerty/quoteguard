# A model reads the invoice, code confirms it

A language model reads most invoices right. In bookkeeping "most" does not help: nobody knows which field is the wrong
one, so a person checks all of them again.

Here the model has to quote the line for every value. Then plain code confirms the field, or sends it to a person with
the reason. These are three real answers of a small model that runs on my laptop:

```
date   15.10.2026    "Leistungsdatum 15.10.2026"            the date of the delivery, not of the invoice
       refused: the label does not say date: 'leistungsdatum'

tax    407,41 €      "zzgl. 19 % MwSt. 407,41 €"            one of two tax rates
       refused: the amounts do not add up: 2624.01 + 407.41, 3065.00

tax    1114,87 €     "Umsatzsteuer (19%): 1.134,87 €"       one digit is wrong, the quote is right
       refused: the quote holds another value
```

## What the code asks

1. Is the quote in the document, word for word?
2. Is the value in the quote?
3. Does the label name this field, in words from a short list? A delivery date is a real date, and still the wrong one.
4. Is it the only number and the only date with such a label? Do net and tax add up to the largest amount in the
   document?

No model checks another model here. [check.py](check.py) is about 200 lines without dependencies.

## What two local models read

Each model read 240 invented invoices with five fields each, sixty of every kind. "Confirmed" are the invoices where
code confirmed all five fields, so nobody has to look at them.

| invoices | model | read wrong | of these caught | right but refused | confirmed |
|---|---|---|---|---|---|
| 5 layouts of mine | Llama 3.2 3B | 26 | 26 | 10 | 32 of 60 |
|  | Gemma 4 12B | 0 | 0 | 7 | 53 of 60 |
| 10 layouts by a model | Llama 3.2 3B | 2 | 2 | 4 | 54 of 60 |
|  | Gemma 4 12B | 0 | 0 | 0 | 60 of 60 |
| 10 with tables | Llama 3.2 3B | 0 | 0 | 53 | 41 of 60 |
|  | Gemma 4 12B | 0 | 0 | 24 | 49 of 60 |
| 10 with traps | Llama 3.2 3B | 0 | 0 | 6 | 54 of 60 |
|  | Gemma 4 12B | 0 | 0 | 0 | 60 of 60 |

Every wrong value was caught, and every confirmed invoice was right. Of the 104 right fields that were refused, 98 had a bad
quote: only the header of the column, or words that are not in the document. In the other 6 a second amount was wrong. The
code does not guess what the model meant.

## What the check would let through

The models made 28 mistakes in 2,400 fields. All of them were caught, and that says little about the check: there
were not many. So [wrong_values.py](wrong_values.py) tries all the mistakes there are. It puts every other number and
date of the invoice in the place of the right one, and every other three amounts that add up. Each time with a quote that
really is in the document.

| version | wrong readings let through, of 16,543 | right readings refused, of 900 |
|---|---|---|
| 1 | 156 | 144 |
| 2 | 463 | 90 |
| 3 | 302 | 0 |
| 4 | 0 | 0 |

I wrote each version after the one before had failed on something:

- **1 to 2:** in a table the label is the header of the column, not the word before the value.
- **2 to 3:** version 2 took any line above for a header, also "Kunde: ...".
- **3 to 4:** I had a list of wrong words such as "Lieferdatum" (delivery date) and "Kundennummer" (customer number). Such a
  list is never complete. "Rechnungsdatum: 28. April 2026" passed 28 as the invoice number, because the label has
  "Rechnung" (invoice) in it. Now there is a list of right words, and any other word sends the field to a person.

With the first three versions the table above looked just as good: no wrong value missed. Only the second question showed
the holes.

Then came the last test. With version 4 finished, a model wrote ten more layouts with as many wrong candidates as it could
think of: delivery dates, customer numbers, the number of an earlier invoice, a deposit. Of 10,344 wrong readings version 4
let none through, and it refused none of the 300 right ones. The versions before it would have let 480, 672 and 480
through.

## What this does not show

- The invoices are invented and the text is clean. There are no scans here.
- One of the two readers, Gemma, also wrote the layouts that are not mine.
- An invoice that is wrong itself passes, as long as its amounts add up.
- The list of words is short and German. An unknown word costs a person a look, it does not cost a wrong booking.

## Run it

```bash
python examples/invoices/run.py --answers examples/invoices/answers/*.json   # counts the saved answers, no model
python examples/invoices/wrong_values.py                                     # no model either, about a minute
python examples/invoices/run.py --model llama3.2:3b                          # asks Ollama on this machine
```

[write_layouts.py](write_layouts.py) let the model write the layouts, ten at a time. Nobody picked: the first text with all
five placeholders was kept. The older versions of the check are in the history of `check.py`.

The code and the tests were written with Claude Code.
