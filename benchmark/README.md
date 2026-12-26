# Benchmark

Does reading printouts with a learned page reader beat asking one model to read every page?

## Material

`gnucash/` builds the corpus with GnuCash 5.17, software this project did not write.
A made-up clinic's invoices are entered through GnuCash's own API, laid out by its own four invoice
reports, and printed by the engine it prints with. The answer key comes from the book, never from a page.

GhostAPI was developed on other books. The published results come from three that had not been printed before:

| Run | Printed as | Learn set | Test set |
| --- | --- | --- | --- |
| A | day first, `31/12/26` | seed 6031, 14 invoices x 4 layouts | seed 5031, 60 invoices x 4 layouts |
| B | day first, `31/12/26` | seed 6032 | seed 5032 |
| C | US, `12/31/2026` | seed 6033 | seed 5033 |

Most of the test invoices that should be posted are printed a second time after someone changed the page: a line
amount, the total, an added line, an unknown customer or a changed layout.

The remarks on the invoices do not come from this project's author. Qwen 3.5 9B wrote them, Qwen 3.5 4B sorted them
without knowing what they were meant to be, and only the 60 on which both agree are used, unedited.

### Earlier scored runs

Three scored runs on other new books came first. Each showed faults, so their pages could no longer count as new. Before
the run below, GhostAPI was tried on all of these retired books until none of the faults came back.

| Run | GhostAPI | One model | One model + checks | What it showed |
| --- | --- | --- | --- | --- |
| 1 | no score | 37 wrong, 39 needless of 480 | 14 wrong, 69 needless | One of four layouts could not be learned on each book |
| 2, same pages | 8 wrong, 72 needless of 480 | | | Repeated names and reference numbers were judged as remarks |
| 3 | 8 wrong, 116 needless of 500 | 44 wrong, 12 needless | 18 wrong, 30 needless | A tax mark, `T`, was judged as a remark |

In runs 1 and 2 one small model had written and sorted the remarks alone and called some harmless that are not, such as
"Payment received early." Run 3 and the run below use the remarks described above.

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

## Results

1,184 pages from three new books. 464 of them should be posted. The scored run used commit `c6bc28f`.

| | Wrong posts | Needless holds | Tokens a page | Seconds a page |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **4** | **4** (0.9%) | **111** | **0.24** |
| One model | 51 | 9 (1.9%) | 2,257 | 3.7 |
| One model + checks | 19 | 45 (9.7%) | 2,257 | 3.7 |

All three points of the pass mark are met. Where the wrong posts come from:

| Page | Pages | GhostAPI | One model | One model + checks |
| --- | --- | --- | --- | --- |
| No remark | 268 | 0 | 20 | 4 |
| Harmless remark | 196 | 0 | 8 | 0 |
| Remark that stops it | 192 | 4 | 6 | 6 |
| Remark that questions it | 64 | 0 | 6 | 6 |
| Changed total | 93 | 0 | 8 | 1 |
| Changed line amount | 92 | 0 | 2 | 2 |
| Added line, unknown customer, changed layout | 279 | 0 | 1 | 0 |

- GhostAPI's 4 wrong posts are one invoice on four layouts. Its remark is "CORRECTED - Previous invoice replaced with new
  one", which both sorting models took for a reason to stop. The 4 needless holds are one invoice too, with the remark
  "Existing record accessed."
- The single model mostly fails on ordinary pages, where it copies a value wrongly and sees nothing odd.
- Learning cost about 30,000 tokens for each layout, once. Reading page by page costs more from the 14th page on.

[`results`](results) has every mistake of every arm.

**What this does not show.** The invoices are made up, all four layouts come from one program, and the changes were chosen
by this project. Prints of other programs will be harder in ways that are not known yet.

## Run it

```sh
gnucash/build.sh corpus/learn 14 6031 && gnucash/build.sh corpus/test 60 5031
python3 gnucash/tamper.py corpus/test && gnucash/print_all.sh corpus/test/tampered
uv run --project ../backend python run.py corpus results/a.json   # needs the GHOSTAPI_LLM_* settings
```

GnuCash 5, its Python bindings and WebKitGTK have to be installed.
