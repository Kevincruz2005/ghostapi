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

| | Right | Wrong | Twice | Missing | Tokens an invoice | Seconds an invoice |
| --- | --- | --- | --- | --- | --- | --- |
| **GhostAPI** | **48 of 48** | 0 | 0 | 0 | 0 | 10.5 |

[`ghostapi.json`](ghostapi.json) has every invoice. The run used commit `23d97bf`, with invoices that were new to the
project. GhostAPI had also entered all 48 of an earlier run right, on other new invoices.

There is no score for the model alone yet. It did far worse in both runs, but part of that was the fault of this
benchmark: the login to the model service ran out in the first, and in the second its last key was not typed if it came
together with the word "done". Both are fixed, and the next run uses new invoices for both.
