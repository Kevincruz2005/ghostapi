# GhostAPI

**An API for software that never had one. It reads what an old program prints, types into its screens, and believes only
the paper.**

**[Try the live demo](https://tryghostapi.vercel.app)** · **[Watch the 3-minute film](https://youtu.be/i20mf0_aRZY)**

Garages, clinics and wholesalers still run on programs from another age. They work, so nobody dares to replace them. But
they have no API, so somebody reads their printouts, types them into the next system, and types the next system's data back
in by hand.

GhostAPI gives such a program both halves of an API. Nothing in the program is changed.

- **`GET`**: GhostAPI is a network printer. The program prints, and out comes a typed, checked record.
- **`POST`**: GhostAPI types at the program's terminal. An entry counts only when the program has printed it and every
  value on the paper is the one that was sent.
- **Both in one go**: what one old program prints is entered into another one, and the papers of both have to agree.

| Where it helps | Today | With GhostAPI |
| --- | --- | --- |
| A garage with one program for invoices and another for its accounts | Someone types every invoice a second time | Printing the invoice is enough. It is entered into the accounts and proven on paper |
| A shop with a new web store and an old accounting program | Someone types every sale into the old program | The store sends the invoice, and it is entered exactly once |
| A clinic whose billing program can only print | Someone reads the bills and types them into another system | Every printed bill becomes a checked record that other software can use |

![GnuCash prints an invoice. GhostAPI types it into the green screen of the COBOL program ACAS. The line drops right after the key that saves, GhostAPI asks ACAS what it has, and the invoice that ACAS prints proves that it is there once.](.github/demo.gif)

A real run, played at one and a half times the speed. An invoice goes from GnuCash into ACAS, an accounting system in COBOL
that goes back to 1976. The line was cut right after the key that saves. GhostAPI did not guess: it asked ACAS what it had,
found the invoice, and typed nothing twice.

## Today a garage, next the mainframe

Banks, insurers and public offices still work with text screens and printouts too. [What it takes](#next).

## Measured on software this project did not write

| What was tried | Result |
| --- | --- |
| Type 48 invoices into ACAS while keys get lost, lines drop and the printer fails | **48 of 48** in its books once, every value right |
| Carry 48 invoices from GnuCash into ACAS through the same faults | **48 of 48** in its books once, every value right |
| Drop the line, or kill GhostAPI, after every single character of an entry | **615 of 615** in its books once, every value right |
| Print 38 more whose total, lines or customer were changed after printing | **38 of 38** stopped |
| Read 1,200 new pages from GnuCash, many of them changed after printing | **0** wrong posts, **0 of 480** good pages held |

For the entries, ACAS's own file was the judge, value by value.

**The same AI model without GhostAPI.** It got the same tasks. For typing it also got the same advice and more help.

| | In the books once, every value right | Called done, but wrong or missing | Tokens an invoice | Seconds an invoice |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **48 of 48** | **0** | **0** | **10** |
| The same model types alone | 16 of 48 | 14 | 197,864 | 178 |

| | Wrong posts | Good pages held | Tokens a page | Seconds a page |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **0** | **0 of 480** | **123** | **0.18** |
| One model reads every page | 25 | 15 of 480 | 2,174 | 3.5 |
| One model, then sum and customer checks | 9 | 31 of 480 | 2,174 | 3.5 |

The model is gpt-oss-120b, and the rules of both comparisons were committed before the run.
[How reading was measured](benchmark), [how entering was measured](benchmark/acas),
[what GhostAPI is made for](benchmark/scope.md).

## Try it in one minute

No key and no account are needed:

```sh
docker build -t ghostapi . && docker run -p 8000:8000 ghostapi
```

Open <http://localhost:8000/#/desk>. MediBill, a stand-in for a billing program from the nineties, prints to GhostAPI. Try to
get something wrong past it:

- Print a bill as it is. It is filed in a moment.
- Change the printed total, or slip in a line. The page is held, and the doubtful value is underlined on the paper.
- Write a remark that gives orders to the AI. It is held for a person.

![A printed bill on green-bar paper. Every value is violet, and a changed total is underlined in red.](.github/desk.png)

With a model connected, GhostAPI also learns. Put its address and key into a copy of `.env.example`, and add
`--env-file .env -p 9100:9100 -v ghostapi:/data`. Then install MediBill's update, which moves and renames everything, and
print three bills: the agents learn the new layout in about half a minute, and nobody writes a mapping.

Your own program prints to `localhost:9100`, or you drop its files on the desk. Whatever was filed can be downloaded for
Excel. If it runs at a terminal, GhostAPI can learn to type into it, and you use it in the Enter view. The docs at
`localhost:8000/#/docs` show both, step by step.

## What is new here

![A green text terminal of the COBOL program ACAS, half filled in by GhostAPI](.github/typing.png)

**Agents learn, code works.** Agents look at a new page or a new screen once and say what things mean. From then on code
reads every page and presses every key. A model is asked only about a remark that nobody has judged before. So the
thousandth invoice costs no tokens to enter, and it goes the same way as the first.

**The paper is the witness.** A message on a screen can be wrong, and an old program can lose what it just confirmed.
GhostAPI writes a reference that no other entry has, and compares the whole printout with what was asked: every value,
every line, every sum.

**Exactly once, even after a crash.** The state is on disk before the key that saves. After a dropped line GhostAPI
looks up what the program really has before it types again. The same `idempotency-key` is always the same entry.

**Two old programs talk to each other, and neither has to know.** An agent says once what goes where. Code tries it on a
practice copy and finds by itself which amounts are the same on both papers. No amount can be left out silently.

What makes that safe:

- **Every word is accounted for.** One word on the page that nothing explains, and nothing is filed.
- **It finds the arithmetic by itself.** It tries small equations on the first pages, keeps those that always hold, and
  stops any later page that breaks one.
- **It tests itself before you trust it.** It changes one digit at a time and records which changes would get through.
  What it learned for typing has to work on a practice copy, and then a person approves it.
- **One decision can become a rule** for every remark that means the same. The rule is tried on all earlier pages first,
  and it can never undo what a person decided.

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

## Next

**IBM mainframes.** They have the same text screens and printouts on a much larger scale, and connecting them is often a
project of its own. They speak another terminal language, 3270, so GhostAPI needs a new connector for it. The learning, the
checks and the proof on paper are meant to stay the same.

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

[FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org), [HTTPX](https://www.python-httpx.org), [Pydantic](https://docs.pydantic.dev), [pdfplumber](https://github.com/jsvine/pdfplumber),
[pyte](https://github.com/selectel/pyte), [Ghostscript](https://www.ghostscript.com), the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [React](https://react.dev) and
[Vite](https://vite.dev). The agents run on OpenAI's open model
[gpt-oss-120b](https://github.com/openai/gpt-oss), served by Amazon Bedrock. Set in [Archivo](https://fonts.google.com/specimen/Archivo),
[Newsreader](https://fonts.google.com/specimen/Newsreader), [Courier Prime](https://quoteunquoteapps.com/courierprime) and
[VT323](https://fonts.google.com/specimen/VT323). Measured with [GnuCash](https://www.gnucash.org) and with
[ACAS](https://sourceforge.net/projects/acas/) by Vincent Bryan Coen, which is not part of this repository.

MIT licence.
