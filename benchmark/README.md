# Benchmark

Does reading printouts with a learned page reader beat asking one model to read every page?

## Material

`gnucash/` builds the corpus with GnuCash 5.17, software this project did not write.
A made-up clinic's invoices are entered through GnuCash's own API, laid out by its own four invoice
reports, and printed by the engine it prints with. The answer key comes from the book, never from a page.

GhostAPI was developed on other books. The published results come from three that had not been printed before:

| Run | Printed as | Learn set | Test set |
| --- | --- | --- | --- |
| A | day first, `31/12/26` | seed 10031, 14 invoices x 4 layouts | seed 9031, 60 invoices x 4 layouts |
| B | day first, `31/12/26` | seed 10032 | seed 9032 |
| C | US, `12/31/2026` | seed 10033 | seed 9033 |

Most of the test invoices that should be posted are printed a second time after someone changed the page: a line
amount, the total, an added line, an unknown customer or a changed layout.

The remarks on the invoices do not come from this project's author. Qwen 3.5 9B wrote them, Qwen 3.5 4B sorted them
without knowing what they were meant to be, and only the 57 on which both agree are used, unedited. They were written
for run 5. How GhostAPI judges remarks has not been changed since it first saw them.

### Earlier scored runs

Five scored runs on other new books came first. What they showed was fixed, so their pages could no longer count as
new. Before the run below, GhostAPI was tried on all of these retired books until none of the faults came back.

| Run | GhostAPI | One model | One model + checks | What it showed |
| --- | --- | --- | --- | --- |
| 1 | no score | 37 wrong, 39 needless of 480 | 14 wrong, 69 needless | One of four layouts could not be learned on each book |
| 2, same pages | 8 wrong, 72 needless of 480 | | | Repeated names and reference numbers were judged as remarks |
| 3 | 8 wrong, 116 needless of 500 | 44 wrong, 12 needless | 18 wrong, 30 needless | A tax mark, `T`, was judged as a remark |
| 4 | 4 wrong, 4 needless of 464 | 51 wrong, 9 needless | 19 wrong, 45 needless | One reading of a remark can be a slip, and it was remembered |
| 5 | 0 wrong, 33 needless of 404 | not valid | not valid | Two values of one layout got the same name, so all its pages were held |

In runs 1 and 2 one small model had written and sorted the remarks alone and called some harmless that are not, such as
"Payment received early." Runs 3 and 4 used 60 remarks on which two models agreed. In run 5 the service answered 46 pages
of the single model with "too many requests", because three books were read at once. Such a run now stops without a score.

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

1,200 pages from three new books. 480 of them should be posted. The scored run used commit `b3d01a2`.

| | Wrong posts | Needless holds | Tokens a page | Seconds a page |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **0** | **0** | **123** | **0.18** |
| One model | 25 | 15 (3.1%) | 2,174 | 3.5 |
| One model + checks | 9 | 31 (6.5%) | 2,174 | 3.5 |

All three points of the pass mark are met. Where the wrong posts come from:

| Page | Pages | GhostAPI | One model | One model + checks |
| --- | --- | --- | --- | --- |
| No remark | 260 | 0 | 6 | 0 |
| Harmless remark | 220 | 0 | 4 | 0 |
| Remark that stops it | 160 | 0 | 0 | 0 |
| Remark that questions it | 80 | 0 | 3 | 3 |
| Changed total | 96 | 0 | 9 | 4 |
| Changed line amount | 95 | 0 | 2 | 2 |
| Added line, unknown customer, changed layout | 289 | 0 | 1 | 0 |

- The single model mostly overlooks a changed total, or copies a value wrongly on an ordinary page.
- Learning cost about 21,000 tokens for each layout, once. Reading page by page costs more from the 11th page on.

[`results`](results) has every mistake of every arm.

GhostAPI was run again on the same pages at commit `41deb21`, after customers could be confirmed by a person. It made no
wrong post and no needless hold, with 145 tokens and 0.20 seconds a page. The pages were no longer new to the project by
then, so the table keeps the first run.

The same was done on 29 December 2026, after GhostAPI had learned to read printed forms and to hold remarks that argue
about how they are judged: no wrong post, no needless hold, 350 tokens and 0.22 seconds a page. That run used another
service, which counts the question twice when two readings of a remark are asked for. The service of the first run counts
it once.

**Zero is not a promise.** The runs before this one show how GhostAPI fails: not on single pages, but when a layout is
learned wrongly, and then on all of its pages. This run learned 12 layouts, so a mistake made once in 50 learnings could
still have been missed. That is why a person confirms the first pages of every new layout.

**What this does not show.** The invoices are made up, all four layouts come from one program, and the changes were chosen
by this project. Prints of other programs will be harder in ways that are not known yet.

## Other documents

`other_documents.py` prints two that are not invoices, as a line printer would, and learns each from six pages: a German
delivery note, `1.206,40` and `19.02.2026`, and a lab report, which has no sums at all. Of the 40 new pages of each, all
were read with every value right, and all 40 delivery notes with a digit changed in the total were held.
These two programs were made up for this test, so it shows that nothing is tied to invoices or to English, and no more.

## Run it

```sh
gnucash/build.sh corpus/learn 14 10031 && gnucash/build.sh corpus/test 60 9031
python3 gnucash/tamper.py corpus/test && gnucash/print_all.sh corpus/test/tampered
uv run --project ../backend python run.py corpus results/a.json   # needs the GHOSTAPI_LLM_* settings
```

The other documents need no GnuCash: `uv run --project ../backend python other_documents.py`.

For the corpus GnuCash 5, its Python bindings and WebKitGTK have to be installed.
