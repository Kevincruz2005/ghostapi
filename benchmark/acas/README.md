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
  sessions whenever it wants one, and the order to check the books before it enters anything again. In trials it was
  helped until it entered every invoice right when nothing went wrong.

## The faults

One per invoice, the same for both: nothing, a key is lost, a key arrives twice, the line drops while typing, the line
drops within 0.4 seconds of the key that saves, the printer loses the page. Each company gets all six in a random order,
so an invoice also meets what the one before left behind.

## The judge

`books.py` reads the invoice file of ACAS itself. Neither GhostAPI nor a printout has a say. Every value of every line
is compared, also the two codes that the colleague names. An invoice is `right`, `wrong`, `twice` or `missing`, and
next to that stands what the one who typed said about it: `done`, or `person` if they asked for one.

The seed, the faults, the prompts and the number of invoices were fixed in a commit before the run whose results are
published. A first run on other invoices did not count: GhostAPI had all 48 right, but the login to the model service ran
out halfway through the other half, and a look at what was there showed that the model alone needed more help.
