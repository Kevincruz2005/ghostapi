# GhostAPI

**An API for software that can only print.**

Hospitals, garages and town halls still run programs from another age. They have no API and no export, so people read
their printouts and type them into the next system. But every one of those programs can print.

GhostAPI is a network printer. A program prints to it, and out comes a typed, checked record that is filed once and can
be queried like any other API. The old program is not changed and does not notice.

![A printed invoice on green-bar paper. Every value is violet, and a doubtful remark is underlined in red.](.github/desk.png)

## What makes it different

**Every word is accounted for.** A page counts as read only if each word on it is explained exactly once, as part of the
form or as a typed value that prints back to the same characters. One word left over, and nothing is filed.

**Agents learn, code reads.** Two agents describe a new layout from three pages, and a third checks their work by eye.
After that, code reads every page without asking a model. Nothing an agent writes is ever run as a program.

**It finds the arithmetic by itself.** Nobody tells it that net plus tax is the total. It tries small equations on the
first pages, keeps those that always hold, and stops any later page that breaks one.

**It knows what it would not notice.** For each layout it changes one digit at a time and records which changes would get
through. A layout whose amounts could be changed unnoticed is not accepted.

**It keeps every meaning that is still possible.** 03/04/26 is April or March. Both stay open until a page such as
25/04/26 settles it, and until then the page is held.

**One decision can become a rule.** Decide once about a remark, and an agent suggests a rule for all that mean the same.
It is tried on every earlier page and on saved tests first, and it can never undo what a person decided.

## How a page travels

```mermaid
flowchart LR
  P[Old program] -- prints --> C[Printer<br/>text, PostScript, PDF]
  C --> R{Does a layout<br/>explain every word?}
  R -- no --> L[Agents learn it<br/>from three pages] --> R
  R -- yes --> K{Do sums, dates<br/>and customer fit?}
  K -- no --> H[Held for a person,<br/>with the reason]
  K -- yes --> A{Does a remark<br/>change anything?}
  A -- unclear --> H
  A -- no --> F[Filed once]
  H -- decision --> F
  H -. rule .-> A
  F --> Q[Typed API<br/>and MCP server]
```

| Who | Does what | Cannot |
| --- | --- | --- |
| Writers A and B | say what the values on a new page mean | say where they are, or run code |
| Tester (code) | tries the layout on every sample and reports each unexplained word | let a word go |
| Checker | reads the same pages by eye, without seeing the layout | see or change the layout |
| Remark reader | judges texts that nobody has judged before | see amounts, or release a page that code has stopped |
| Rule writer | turns one decision into a rule | switch a rule on |

## Results

1,200 pages printed by GnuCash 5.17, software this project did not write, from three books that were new to GhostAPI.
Many were changed after printing: a total, a line amount, an added line, an unknown customer. The remarks were written by
other models, and the rules were committed before the run.

| | Wrong posts | Good pages held | Tokens a page | Seconds a page |
| --- | --- | --- | --- | --- |
| **GhostAPI** | **0** | **0 of 480** | **123** | **0.18** |
| One model reads every page | 25 | 15 of 480 | 2,174 | 3.5 |
| One model, then sum and customer checks | 9 | 31 of 480 | 2,174 | 3.5 |

All arms use the same model, gpt-oss-120b. [How it was measured](benchmark), with the five earlier runs that went worse,
what each of them led to, and why zero is not a promise.

Nothing is tied to invoices or to English. A German delivery note and a lab report without any sums are learned the same
way, and all 40 new pages of each came out right.

## Try it

```sh
cp .env.example .env        # add the address and key of a model service
docker build -t ghostapi .
docker run --env-file .env -p 8000:8000 -p 9100:9100 -v ghostapi:/data ghostapi
```

Open <http://localhost:8000/#/desk>. The desk comes with two programs whose layouts were already learned: MediBill, a stand-in
for a billing program from the nineties, and invoices that GnuCash 5.17 really printed. Change a total, slip in a line or
install MediBill's update, and see what happens.

To use your own program, set `GHOSTAPI_PRINTER_TOKEN` in `.env` and add a generic PostScript or text printer at
`localhost:9100`. What it receives is at `localhost:8000/#/open/YOUR-TOKEN`. Agents learn the layout from the first three
pages. Once you have confirmed three pages that raise no other doubt, the rest are filed on their own. A new customer is
confirmed once, or comes from a list in `GHOSTAPI_CUSTOMERS`.

The docs at `localhost:8000/#/docs` say more about all of this.

Set `GHOSTAPI_DELIVER_TO` to have every filed record sent on to another system. It is signed, carries a key that stays the
same on every try, and is tried until it arrives. Or ask for the records yourself, or let an AI agent ask over MCP:

```sh
curl "localhost:8000/v1/invoice?invoice_date_from=2026-04-01" -H "Authorization: Bearer $TOKEN"
claude mcp add --transport http printed-records http://localhost:8000/mcp/ --header "Authorization: Bearer $TOKEN"
```

The API view shows both commands with your own token.

## Develop

```sh
cd backend  && uv sync && uv run uvicorn --factory ghostapi.api:from_env --port 8000
cd frontend && pnpm install && pnpm dev
```

| Folder | What is in it |
| --- | --- |
| [`backend`](backend/src/ghostapi) | Python 3.12, FastAPI, SQLite. `reader.py` runs layouts, `learn.py` holds the agents, `laws.py` finds the arithmetic, `attack.py` looks for what would go unnoticed, `service.py` follows a page from printing to filing, `mcp.py` answers agents |
| [`frontend`](frontend/src) | React and TypeScript. `Sheet.tsx` draws the page, `old/` is MediBill |
| [`benchmark`](benchmark) | GnuCash corpus, scoring and rules |

Checks: `uv run pytest`, `uv run pyright` and `uv run ruff check` in `backend`, `pnpm check` in `frontend`.

## Limits

- A page printed as a picture has no words to read. GhostAPI refuses it and does not guess.
- Paper shows how things were when it was printed. Every record carries that time and never claims to be current.
- A value that nothing else on the page confirms, such as an invoice number, can be wrong without anyone noticing. Each
  layout shows which values those are.
- MediBill was written for this project. The benchmark uses GnuCash, which was not.

## Built with

[FastAPI](https://fastapi.tiangolo.com), [Pydantic](https://docs.pydantic.dev), [pdfplumber](https://github.com/jsvine/pdfplumber),
[Ghostscript](https://www.ghostscript.com), the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [React](https://react.dev) and [Vite](https://vite.dev). Set in
[Archivo](https://fonts.google.com/specimen/Archivo), [Courier Prime](https://quoteunquoteapps.com/courierprime) and
[VT323](https://fonts.google.com/specimen/VT323). Test invoices were printed with [GnuCash](https://www.gnucash.org).

MIT licence.
