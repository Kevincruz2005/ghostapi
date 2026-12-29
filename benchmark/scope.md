# Scope

What GhostAPI is made for, and what it leaves to a person.

## Reading

- It reads text that a program prints: plain text for line printers, PostScript and PDF. A page printed as a picture has
  no words to read, so it is refused and not guessed.
- Paper shows how things were when it was printed. Every record carries that time and never claims to be current.
- A value that nothing else on the page confirms, such as an invoice number, can be wrong without anyone noticing. Each
  layout shows which values those are.
- One print job is one document.
- It takes for fixed wording what is the same on all pages it learns from. If every customer lives in the same town, it
  cannot learn the address before a page with another town comes.
- A new layout files on its own after a person has confirmed three of its pages, or ten if it has an amount that nothing
  else on the page confirms.

## Entering

- It types into programs with a text screen of 80 columns and 24 rows, not into windows.
- It needs a practice copy of the program to learn on, and a reference field that is printed.
- The terminal server has to end the last session before it opens a new one. Otherwise a session whose line has dropped
  could still save something after GhostAPI has looked it up. The docs show how.
- The program has to be able to print a document again from its number. That is how GhostAPI finds out what was saved.
- A value that the program never prints cannot be proven, so a person looks at such an entry.
- If something stays in doubt after three tries, a person gets it, with the reason and the last words on the screen.

## What the benchmarks show, and what not

- The invoices in both are made up. The programs, GnuCash and ACAS, are not.
- Entering was measured with one program and one kind of document.
- Zero mistakes in a run is not a promise. [The reading benchmark](README.md) lists the earlier runs that went worse,
  and what each of them led to.
- MediBill, on the desk, was written for this project.
