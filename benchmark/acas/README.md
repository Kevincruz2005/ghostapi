# Entering invoices when things go wrong

Is every invoice in the books exactly once, with every value right, even if a key gets lost, the line drops or the
printer fails? GhostAPI and the same AI model on its own enter the same invoices into the same program.

## The program

[ACAS](https://sourceforge.net/projects/acas/) 3.01.07, an accounting system in COBOL that goes back to 1976. This project
did not write it and does not contain it. It ran in a container without a way to the internet, built with GnuCOBOL,
with one set of books for each company. A small script opened it for each connection, as the docs of GhostAPI describe,
and its `lpr` sent every print job to the port of the benchmark.

## The two

- **GhostAPI** types the way that agents had learned on a practice copy (`backend/src/ghostapi/demo/way.json`). While
  it enters, no model is asked.
- **The model alone** is gpt-oss-120b, which GhostAPI learns with too. It sees every screen, every page that is printed
  and its last 25 moves, and decides every key. It gets what can be given away of GhostAPI: the same advice, a
  description of the field where the cursor waits, code that brings each value into the form and width of its field and
  drops a key that the program no longer waits for, the traps of ACAS that were found while GhostAPI was built, new
  sessions whenever it wants one, and the order to check the books before it enters anything again.

## The faults

One per invoice, the same for both: nothing, a key is lost, a key arrives twice, the line drops while typing, the line
drops within 0.4 seconds of the key that saves, the printer loses the page. Each company gets all six in a random order,
so an invoice also meets what the one before left behind.

## The judge

`books.py` reads the invoice file of ACAS itself. Neither GhostAPI nor a printout has a say. Every value of every line
is compared, also the two codes that the colleague names. An invoice is `right`, `wrong`, `twice` or `missing`, and
next to that stands what the one who typed said about it: `done`, or `person` if they asked for one.

## Results

48 invoices for each, 8 with every fault and 8 without one. The run used commit `d408a98`.

| | Right | Called done, but wrong or missing | Given to a person | Tokens an invoice | Seconds an invoice |
| --- | --- | --- | --- | --- | --- |
| **GhostAPI** | **48** | **0** | **0** | **0** | **10.3** |
| The model alone | 16 | 14 | 18 | 197,864 | 177.7 |

| Right, by fault | GhostAPI | The model alone |
| --- | --- | --- |
| Nothing | 8 of 8 | 2 of 8 |
| A key is lost | 8 of 8 | 1 of 8 |
| A key arrives twice | 8 of 8 | 2 of 8 |
| The line drops while typing | 8 of 8 | 5 of 8 |
| The line drops at the key that saves | 8 of 8 | 4 of 8 |
| The printer loses the page | 8 of 8 | 2 of 8 |

- The model can do the work: it entered 7 of the 8 invoices right that came first in their company, although most of
  those had a fault. Of the last three only 2 of 24 were right, because one mishap spoils what comes after it. A number
  that was given out twice makes ACAS print an older invoice, and the model often took that for its own.
- 11 of the 14 invoices that it called done were not in the books at all.
- In three of the invoices of the model alone the printer had no page to lose, because it never came that far.
- Learning the way cost GhostAPI about 65,000 tokens, once. That is a third of what the model needs for one invoice.

[`results.json`](results.json) has every invoice and what was said about it. GhostAPI had also entered all 48 right in each
of two earlier runs, on other new invoices. Those runs gave no score to the model alone, because the benchmark was at
fault: the login to the model service ran out in one, and in the other the last key of the model was not typed if it came
together with the word "done". After that, a typist that makes no mistakes got 16 of 16 right the way the model types.

## Stopped at every single key

Faults that come by chance can miss the one bad moment. So `every_cut.py` stops GhostAPI once before and once after every
key it sends for an invoice of two lines, each time with a new invoice in new books. ACAS's file is the judge again.

| What happens | Places | In the books once, every value right |
| --- | --- | --- |
| The line drops | 108 | **108** |
| GhostAPI itself is killed and started again | 108 | **108** |
| The invoice was just saved when the line dropped, and it drops again during the look-up | 32 | **32** |

All 248 were also called done, and none needed a person. [`every_cut.json`](every_cut.json) has each of them. In an earlier
run the test asked for the same invoice twice at one place, and found it twice in the books. That was a mistake of the
test and is corrected.

## What this does not show

This is one program, one kind of document and one model. A stronger model would do better on its own, and would still have
nothing that proves an entry.
