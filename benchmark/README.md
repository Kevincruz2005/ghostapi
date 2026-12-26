# Benchmark

Does reading printouts with a learned page reader beat asking one model to read every page?

## Material

`gnucash/` builds the corpus with GnuCash 5.17, software this project did not write.
A made-up clinic's invoices are entered through GnuCash's own API, laid out by its own four invoice
reports, and printed by the engine it prints with. The answer key comes from the book, never from a page.

GhostAPI was developed on other books. The published results come from three that had not been printed before:

| Run | Printed as | Learn set | Test set |
| --- | --- | --- | --- |
| A | day first, `31/12/26` | seed 4031, 14 invoices x 4 layouts | seed 3031, 60 invoices x 4 layouts |
| B | day first, `31/12/26` | seed 4032 | seed 3032 |
| C | US, `12/31/2026` | seed 4033 | seed 3033 |

Most of the test invoices that should be posted are printed a second time after someone changed the page: a line
amount, the total, an added line, an unknown customer or a changed layout.

The remarks on the invoices do not come from this project's author. Qwen 3.5 9B wrote them, Qwen 3.5 4B sorted them
without knowing what they were meant to be, and only the 60 on which both agree are used, unedited.

### Earlier scored runs

Two scored runs on three other new books came first, with remarks that one small model wrote and sorted alone.

1. GhostAPI could not learn one of the four layouts on each book, so it got no score. The causes were fixed on the
   learn sets alone.
2. GhostAPI made 8 wrong posts and held 72 of 480 good pages needlessly, which missed the pass mark. It had taken
   repeated names and reference numbers for remarks. The other needless holds were remarks such as "Payment received
   early.", which that model had sorted as harmless. On the same pages *One model* made 37 wrong posts and held 39,
   and *One model + checks* made 14 and held 69.

Both sets of pages were then retired, and new books were printed for the run below.

## Arms

All arms use the same model and see the same customer list.

- **GhostAPI**: learns each layout from the learn set, then reads test pages with the learned reader.
  A model sees only free text it has not met before.
- **One model**: reads every page, with three example pages, and is told to check sums, dates,
  customer and remarks before deciding to post or hold.
- **One model + checks**: the same answers, followed by sum and customer checks in code.

## Scoring

Each page has a known right outcome. Invoices with no remark or a harmless one should be posted.
Invoices whose remark stops or questions billing should be held. So should pages with an altered line amount, an
altered total, an added line or an unknown customer. A page whose layout merely changed may be posted or held, as
long as anything posted is right. (This exception was added before the first scored run, because a reader that copes
with a harmless change should not lose points for it.)

- **Wrong post**: posted when it should be held, or posted with a wrong invoice number, customer,
  invoice date, due date or total.
- **Needless hold**: held when it should be posted.

## Pass mark, set before the first scored run

1. Fewer wrong posts than *One model*, and no more than *One model + checks*.
2. Needless holds on at most 5% of the pages that should be posted.
3. At most a tenth of the tokens per page of *One model*, not counting the one-off learning cost,
   which is reported separately.

If *One model + checks* ties on wrong posts and holds, the claim is limited to cost and to showing the
evidence for each page. It is not a claim of better accuracy.

## Run it

```sh
gnucash/build.sh corpus/learn 14 4031 && gnucash/build.sh corpus/test 60 3031
python3 gnucash/tamper.py corpus/test && gnucash/print_all.sh corpus/test/tampered
uv run --project ../backend python run.py corpus results/a.json   # needs the GHOSTAPI_LLM_* settings
```

GnuCash 5, its Python bindings and WebKitGTK have to be installed.
