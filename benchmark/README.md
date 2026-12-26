# Benchmark

Does reading printouts with a learned page reader beat asking one model to read every page?

## Material

`gnucash/` builds the corpus with GnuCash 5.17, software this project did not write.
A made-up clinic's invoices are entered through GnuCash's own API, laid out by its own four invoice
reports, and printed by the engine it prints with. The answer key comes from the book, never from a page.

| Set | Book | Pages |
| --- | --- | --- |
| learn | seed 11 | 14 invoices x 4 layouts |
| test | seed 77 | 60 invoices x 4 layouts |
| tampered | seed 77 | test pages changed after the fact: a line amount, the total, an added line, an unknown customer, a changed layout |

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

## Pass mark, set before the first run

1. Fewer wrong posts than *One model*, and no more than *One model + checks*.
2. Needless holds on at most 5% of the pages that should be posted.
3. At most a tenth of the tokens per page of *One model*, not counting the one-off learning cost,
   which is reported separately.

If *One model + checks* ties on wrong posts and holds, the claim is limited to cost and to showing the
evidence for each page. It is not a claim of better accuracy.
