# GhostAPI

**An API for software that never had one. It reads what an old program prints, types into its screens, and believes only
the paper.**

Hospitals, garages and town halls still run on programs from another age. They have no API and no export, so people read
printouts and type them into the next system, and type the next system's data back in by hand.

GhostAPI gives such a program both halves of an API, and nothing in the program is changed:

- **`GET`**: GhostAPI is a network printer. The program prints, and out comes a typed, checked record.
- **`POST`**: GhostAPI types at the program's terminal. An entry counts only when the program has printed it and every
  value on the paper is the one that was sent.
- **Both in one go**: what one old program prints is entered into another one, and the papers of both have to agree.

| It types into an accounting system that goes back to 1976 | The program's own printout is the proof |
| --- | --- |
| ![A green text terminal of the COBOL program ACAS, half filled in by GhostAPI](.github/typing.png) | ![The invoice that ACAS printed, stamped Entered. The line had dropped right after the key that saves.](.github/proof.png) |

In the pictures the line was cut right after the key that saves. GhostAPI did not guess. It asked the program itself,
found the invoice, and did not type it twice.

## Measured on software this project did not write

**Reading.** 1,200 pages printed by [GnuCash](https://www.gnucash.org), from books that were new to GhostAPI. Many were
changed after printing: a total, a line amount, an added line, an unknown customer.

| | Wrong posts | Good pages held | Tokens a page | Seconds a page |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **0** | **0 of 480** | **123** | **0.18** |
| One model reads every page | 25 | 15 of 480 | 2,174 | 3.5 |
| One model, then sum and customer checks | 9 | 31 of 480 | 2,174 | 3.5 |

**Entering.** 48 new invoices typed into [ACAS](https://sourceforge.net/projects/acas/), an accounting system in COBOL. For
five of every six something went wrong on the way: a key was lost, a key arrived twice, the line dropped while typing or
at the key that saves, or the printer lost the page. ACAS's own file was the judge, value by value.

| | In the books once, every value right | Called done, but wrong or missing | Tokens an invoice | Seconds an invoice |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **48 of 48** | **0** | **0** | **10** |
| The same model types alone | 16 of 48 | 14 | 197,864 | 178 |

In both tables the model is gpt-oss-120b, and the rules were committed before the run.

**From one old program into another.** GnuCash printed 48 invoices, GhostAPI typed them into ACAS, and the same faults
happened on the way. **48 of 48 were in the books of ACAS once, with every value right.** Of 38 pages that were changed
after printing, none got there.

**Stopped at every character.** Then the same invoice was entered 615 times, and each time something stopped at another
place: the line dropped after one more character, or GhostAPI itself was killed there. **All 615 were in the books exactly
once, with every value right.**

[How reading was measured](benchmark), [how entering was measured](benchmark/acas).

## What is new here

**Agents learn, code works.** Agents look at a new page or a new screen once and say what things mean. From then on code
reads every page and presses every key. A model is asked only about a remark that nobody has judged before. So the
thousandth invoice costs no tokens to enter, and it goes the same way as the first.

**The paper is the witness.** A message on a screen can be wrong, and an old program can lose what it just confirmed.
GhostAPI writes a reference that no other entry has, and compares the whole printout with what was asked: every value,
every line, every sum.

**Two old programs talk to each other, and neither has to know.** An agent says once what goes where. Code tries it on a
practice copy and finds by itself which amounts are the same on both papers. No amount can be left out silently, and a
value that never varied before stops the page if it does.

**Exactly once, even after a crash.** The state is on disk before the key that saves. After a dropped line GhostAPI
looks up what the program really has before it types again. The same `idempotency-key` is always the same entry.

**Every word is accounted for.** A page counts as read only if each word on it is explained exactly once. One word left
over, and nothing is filed.

**It finds the arithmetic by itself.** Nobody says that net plus tax is the total. GhostAPI tries small equations on the
first pages, keeps those that always hold, and stops any later page that breaks one.

**It tests itself before you trust it.** For each layout it changes one digit at a time and records which changes would
get through. What was learned for typing has to work for new examples on a practice copy, and then a person approves it.

**One decision can become a rule.** Decide once about a remark, and an agent suggests a rule for all that mean the same.
It is tried on every earlier page first, and it can never undo what a person decided.

## Architecture

```mermaid
flowchart LR
  A[Apps and<br/>AI agents] -- "POST<br/>or MCP" --> E[Type and check<br/>every field]
  E -- keys --> O[(Old program,<br/>unchanged)]
  O -- print job --> R[Explain every word,<br/>check sums and dates]
  R --> V{Does the paper<br/>show what<br/>was sent?}
  V -- yes --> F[Filed once:<br/>GET, MCP, webhook]
  V -- no --> H[A person<br/>decides]
  V -- not sure --> Q[Look up what<br/>the program has]
  Q -- keys --> O
  X[/Agents, once:<br/>the way through<br/>the screens/] -.-> E
  L[/Agents, once:<br/>the layout<br/>of the page/] -.-> R
```

Solid lines run every time, in code. Dotted lines are learned once, by agents. Pages that people print themselves take
the same path: if every word is explained and the sums, the dates, the customer and the remarks are in order, the page
is filed. Otherwise a person sees it, with the reason marked on the paper.

Every agent has one narrow job, and none of them can release what code has stopped.

| Who | Does what | Cannot |
| --- | --- | --- |
| Layout writers A and B | say what the values on a new page mean | say where they are, or run code |
| Checker | reads the same pages by eye, without seeing the layout | see or change the layout |
| Explorer | says what each field of a new screen asks for, on a practice copy | touch the real books |
| Connector | says what a value of one program is called in another | say what an amount is, or carry a page |
| Remark reader | judges texts that nobody has judged before | see amounts, or release a page |
| Rule writer | turns one decision into a rule | switch a rule on |
| Code | finds positions, widths, forms, sums and the key that saves; reads, types, checks | let one word go unexplained |

Nothing an agent writes is ever run as a program. Text on a page that gives orders to an AI is held for a person.

### Check it yourself

| Claim | Code | Test |
| --- | --- | --- |
| Every word is explained exactly once | [`reader.py`](backend/src/ghostapi/reader.py) | [`test_reader.py`](backend/tests/test_reader.py) |
| Finds its own arithmetic | [`laws.py`](backend/src/ghostapi/laws.py) | [`test_laws.py`](backend/tests/test_laws.py) |
| Attacks its own layouts | [`attack.py`](backend/src/ghostapi/attack.py) | [`test_attack.py`](backend/tests/test_attack.py) |
| Learns the way through unknown screens | [`explore.py`](backend/src/ghostapi/explore.py), [`practice.py`](backend/src/ghostapi/practice.py) | [`test_practice.py`](backend/tests/test_practice.py) |
| Never enters twice, whenever the line drops | [`enter.py`](backend/src/ghostapi/enter.py) | [`test_enter.py`](backend/tests/test_enter.py) |
| Proves an entry with the printout | [`proof.py`](backend/src/ghostapi/proof.py) | [`test_enter.py`](backend/tests/test_enter.py) |
| Carries a page into another program and compares both papers | [`bridge.py`](backend/src/ghostapi/bridge.py) | [`test_bridge.py`](backend/tests/test_bridge.py) |
| Holds remarks that give orders | [`remarks.py`](backend/src/ghostapi/remarks.py) | [`test_remarks.py`](backend/tests/test_remarks.py) |
| Offers typed tools to AI agents | [`mcp.py`](backend/src/ghostapi/mcp.py) | [`test_mcp.py`](backend/tests/test_mcp.py), [`test_program.py`](backend/tests/test_program.py) |

The tests need no model and no old program. They bring [a small one](backend/tests/old_program.py) with the same traps: it
loses its count in a crash, complains and prints the wrong invoice, and prints pages of invoices that do not exist.

## Use it

Ask for what was printed, or have something entered:

```sh
curl "localhost:8000/v1/invoice?invoice_date_from=2026-04-01" -H "Authorization: Bearer $TOKEN"
curl localhost:8000/v1/invoice -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: order-70812" --json @invoice.json
```

Or let an AI agent do both. It gets typed tools such as `find_invoice` and `enter_invoice`:

```sh
claude mcp add --transport http ghostapi http://localhost:8000/mcp/ --header "Authorization: Bearer $TOKEN"
```

`localhost:8000/v1/openapi.json` describes the API that was learned. With `GHOSTAPI_DELIVER_TO`, every filed record is also
sent on to another system, signed, and tried again until it arrives.

## Try it

```sh
cp .env.example .env        # add the address and key of a model service
docker build -t ghostapi .
docker run --env-file .env -p 8000:8000 -p 9100:9100 -v ghostapi:/data ghostapi
```

![A printed bill on green-bar paper. Every value is violet, and a doubtful remark is underlined in red.](.github/desk.png)

Open <http://localhost:8000/#/desk> and try to get something wrong past it:

1. Print a bill from MediBill, a stand-in for a billing program from the nineties. It is filed in a moment.
2. Change the printed total, slip in a line, or add a remark that gives orders to the AI. Each page is held, with the
   reason underlined on the paper.
3. Install MediBill's update, which moves and renames everything, and print three bills. The agents learn the new layout
   in about half a minute, and nobody writes a mapping.

For your own program, add a printer at `localhost:9100`. If it runs at a terminal, GhostAPI can also learn to type into it,
and the Enter view appears. The docs at `localhost:8000/#/docs` show both, step by step.

**Next: IBM mainframes.** They have the same problem on a larger scale: text screens, printouts and no easy API. They speak
another terminal language, 3270, so GhostAPI needs a new connector for them. The learning, the checks and the proof on
paper are meant to stay the same.

## Develop

```sh
cd backend  && uv sync && uv run uvicorn --factory ghostapi.api:from_env --port 8000
cd frontend && pnpm install && pnpm dev
```

| Folder | What is in it |
| --- | --- |
| [`backend`](backend/src/ghostapi) | Python 3.12, FastAPI, SQLite. `service.py` follows a page from printing to filing, `enter.py` an entry from the request to the proof |
| [`frontend`](frontend/src) | React and TypeScript. `Sheet.tsx` draws the page, `EnterView.tsx` shows the terminal, `old/` is MediBill |
| [`benchmark`](benchmark) | Both benchmarks with their rules and results, and the [scope](benchmark/scope.md) of GhostAPI |

Checks: `uv run pytest`, `uv run pyright` and `uv run ruff check` in `backend`, `pnpm check` in `frontend`.

## Built with

[FastAPI](https://fastapi.tiangolo.com), [Pydantic](https://docs.pydantic.dev), [pdfplumber](https://github.com/jsvine/pdfplumber),
[pyte](https://github.com/selectel/pyte), [Ghostscript](https://www.ghostscript.com), the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [React](https://react.dev) and
[Vite](https://vite.dev). Set in [Archivo](https://fonts.google.com/specimen/Archivo),
[Newsreader](https://fonts.google.com/specimen/Newsreader), [Courier Prime](https://quoteunquoteapps.com/courierprime) and
[VT323](https://fonts.google.com/specimen/VT323). Measured with [GnuCash](https://www.gnucash.org) and with
[ACAS](https://sourceforge.net/projects/acas/) by Vincent Bryan Coen, which is not part of this repository.

MIT licence.
