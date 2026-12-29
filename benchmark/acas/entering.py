"""Is every invoice in the books exactly once, with the right values, when things go wrong on the way?

GhostAPI and the same AI model on its own enter the same invoices into ACAS, with the same faults. The answer comes from
the files of ACAS. See README.md for how to set it up.

Usage: uv run --project ../../backend python entering.py ADDRESS PRINTER BOOKS OUT.json [--companies N] [--each N]
  ADDRESS   host:port of a terminal server that opens a new company for each name it gets on the first line
  PRINTER   host:port to listen on for what ACAS prints
  BOOKS     the folder where that server keeps the companies
"""

import argparse
import json
import queue
import random
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from books import invoices, same
from pydantic import BaseModel

from ghostapi.capture import BadJob, PrinterServer, page_from_job
from ghostapi.demo import accounts, task
from ghostapi.enter import REFERENCE, Typist
from ghostapi.explore import KEYS
from ghostapi.llm import Model
from ghostapi.page import join
from ghostapi.program import JOB_NAME
from ghostapi.route import DoesNotFit, typed
from ghostapi.store import Store, now
from ghostapi.terminal import LineDropped, Screen, Terminal

SEED = 48210077  # not used while anything was being developed
FAULTS = ["nothing", "a key is lost", "a key arrives twice", "the line drops while typing",
          "the line drops at the key that saves", "the printer loses the page"]  # fmt: skip
GOODS = [("BRK-PAD", "Front brake pads", "1450.50"), ("LAB-HR", "Labour, fitting", "600.00"),
         ("OIL-5W30", "Engine oil 5W-30, 4 l", "2380.00"), ("FLT-AIR", "Air filter", "415.25"),
         ("WPR-22", "Wiper blade 22 inch", "329.90"), ("TYR-195", "Tyre 195/65 R15", "5210.00"),
         ("BAT-45", "Battery 45 Ah", "4899.00"), ("WHL-ALN", "Wheel alignment", "750.00")]  # fmt: skip
MOVES = 160  # that the model on its own may make for one invoice
PATIENCE = 8.0  # seconds that a page may take to come out

ALONE = """You use an old program at a text terminal, as a careful clerk does. Enter ONE invoice into it:
{wanted}

What a colleague says about entering: {advice}
What they say about printing an invoice again: {again}
What else is known about this program:
- Type one value for the field where the cursor is, then enter. The value is brought into the form and the width of its
  field for you, also a date such as 2026-12-31. An empty text with enter keeps what the field shows, and
  one space empties the field.
- What a field shows already is left over or a guess, such as today's date. Compare it with what is wanted.
- Each line of goods is entered field by field. After the last line, empty the product field with one space and enter.
- After the key that saves, the program prints the invoice. The number of the next invoice is written to disk only when
  the program is left through its menus, so always leave it that way: 9 in the invoice menu, X in the first menu.
- "22 Key Exists" means that the number was taken, nothing was saved, and an older invoice is printed. Leaving through
  the menus and entering it again gives a new number.

The invoice has to be in the books exactly once, with every value right. Things can go wrong on the way: keys can get
lost, the line can drop, a page can get lost in the printer. If the line drops, you are put into a new session. Before
you enter the invoice again, make sure that it is not in the books already.

You see the screen, your last moves and the pages that came out of the printer. Answer with one move:
- think: one short sentence.
- text: what to type now, or empty. key: the key after it, or none.
- state: "working" until everything is done. "restart" drops this session with everything that is not saved yet and
  opens a new one, for example if an entry is spoiled. "done" only when the invoice is in the books once, with every
  value right, and you have left the program. "person" if you cannot find out, so that a person has to look."""


class Move(BaseModel):
    think: str
    text: str
    key: Literal["enter", "tab", "escape", "none"]
    state: Literal["working", "restart", "done", "person"]


class Fault:
    """One thing that goes wrong during one invoice, whoever types."""

    def __init__(self, kind: str, wanted: dict[str, Any], rng: random.Random):
        self.kind, self.over = kind, kind == "nothing"
        self.first = wanted["lines"][0]["product"]
        self.skip, self.where, self.wait = rng.randint(0, 5), rng.random(), rng.uniform(0, 0.4)

    def happens(self) -> bool:
        first, self.over = not self.over, True
        return first


class Line(Terminal):
    """A line to the program on which the fault happens."""

    def __init__(self, address: tuple[str, int], company: str, fault: Fault, watch: Any = None):
        self.fault = fault
        super().__init__(address, watch or (lambda screen: None), company)

    def send(self, keys: str) -> None:
        text, fault, screen = keys, self.fault, self.screen()
        word = text.strip("\r\n\t\x1b ")
        if fault.kind.startswith("a key") and not fault.over and len(word) >= 4:
            if fault.skip:
                fault.skip -= 1
            elif fault.happens():
                at = text.index(word) + int(fault.where * len(word))
                text = text[:at] + text[at + 1 :] if "lost" in fault.kind else text[: at + 1] + text[at:]
        if fault.kind.endswith("while typing") and fault.first in screen.text() and not fault.over:
            if fault.skip:
                fault.skip -= 1
            elif fault.happens():
                self.hang_up()
        super().send(text)
        saves = "Ok to Print" in screen.text() and "\r" in text and "(Y/N) ? [N" not in screen.text()
        if fault.kind.endswith("that saves") and saves and fault.happens():
            time.sleep(fault.wait)
            self.hang_up()


class Company:
    """One company with books of its own, in which one of the two enters invoices."""

    def __init__(self, name: str, address: tuple[str, int]):
        self.name, self.address, self.fault = name, address, Fault("nothing", {"lines": [{"product": ""}]}, random)  # type: ignore[arg-type]
        self.pages: queue.Queue[bytes] = queue.Queue()
        self.takes: Callable[[bytes], object] = self.pages.put

    def printed(self, job: bytes) -> None:
        if self.fault.kind.startswith("the printer") and self.fault.happens():
            return
        self.takes(job)

    def line(self, watch: Any = None) -> Terminal:
        return Line(self.address, self.name, self.fault, watch)


class GhostAPI:
    """Types the way it learned before on a practice copy."""

    def __init__(self, company: Company, way: dict[str, Any], store: Store | None = None):
        self.store = store = store or Store()
        if not store.one("workspace", id="w"):
            store.add("workspace", id="w", created=now())
            store.add("way", workspace="w", program="acas", document="invoice", learned=way, created=now(), approved=1)
        self.typist = Typist(store, lambda _, watch: company.line(watch), lambda *_: 0, paper=PATIENCE)
        company.takes = lambda job: self.typist.takes_paper("w", job)
        self.tokens = 0

    def enter(self, number: int, wanted: dict[str, Any]) -> tuple[str, str, str]:
        row = self.typist.ask("w", "acas", str(number), {k: v for k, v in wanted.items() if k != REFERENCE})
        row = self.typist.work("w", row["id"])
        return row["state"], row["wanted"][REFERENCE], row["message"]


class ModelAlone:
    """The same model looks at every screen and decides every key."""

    def __init__(self, company: Company, model: Model):
        self.company, self.model = company, model

    @property
    def tokens(self) -> int:
        return self.model.usage.tokens

    def enter(self, number: int, wanted: dict[str, Any]) -> tuple[str, str, str]:
        told = task()
        system = ALONE.format(wanted=json.dumps(wanted, indent=1), advice=told.advice, again=told.again)
        moves: list[str] = []
        pages: list[str] = []
        forms: dict[tuple[str, int, int], str] = {}  # how each field wrote its value before anybody typed there
        line = self.company.line()
        try:
            for _ in range(MOVES):
                screen = line.look()
                if line.closed:
                    moves.append("(The session has ended. This is a new one.)")
                    line.close()
                    line = self.company.line()
                    screen = line.look()
                while not self.company.pages.empty():
                    try:
                        page = page_from_job(self.company.pages.get())
                    except BadJob:
                        pages.append("(an empty page)")
                        continue
                    rows: dict[int, list[Any]] = {}
                    for word in page.words:
                        rows.setdefault(round(word.y), []).append(word)
                    pages.append("\n".join(join(rows[y]) for y in sorted(rows)))
                move = self.model.ask(Move, [{"role": "system", "content": system},
                                             {"role": "user", "content": self.ask(screen, moves, pages)}])  # fmt: skip
                if move.state == "restart":
                    line.hang_up()
                    continue
                text, field = move.text, screen.field()
                if text and field:
                    with suppress(DoesNotFit):  # then it is typed as it is
                        first = forms.setdefault((screen.title, field.row, field.column), field.shown)
                        text = typed(text, replace(field, shown=first))
                moves.append(f"typed {move.text!r}, key {move.key} ({move.think[:120]})")
                with suppress(LineDropped, OSError):  # it sees the end of the session with the next look
                    line.send(text)
                    now = line.look() if text else screen
                    if now.title == screen.title and now.row == screen.row:
                        line.send(KEYS[move.key])
                    else:  # a menu takes one letter at once, and the key would end up in the next field
                        moves.append("(The program went on at once, so the key was not sent.)")
                if move.state != "working":  # its last key counts too, which is often the one that leaves the program
                    line.look()
                    return move.state, wanted[REFERENCE], move.think
                if "Ok to Print" in screen.text():
                    time.sleep(2)  # so that the page is there with the next look
            return "person", wanted[REFERENCE], f"Not finished after {MOVES} moves"
        finally:
            line.close()

    def ask(self, screen: Screen, moves: list[str], pages: list[str]) -> str:
        rows = [f"{n + 1:2}|{row}" for n, row in enumerate(screen.lines)]
        printed = "\n\n".join(f"Page {n}:\n{page}" for n, page in list(enumerate(pages, 1))[-2:]) or "none yet"
        last = "\n".join(f"{n}. {move}" for n, move in list(enumerate(moves, 1))[-25:]) or "none yet"
        field = screen.field()
        waits = f"a field with room for {field.width} characters that shows '{field.shown}'" if field else "a key"
        where = screen.label or screen.heading
        return "\n\n".join([
            f"Pages that came out of the printer for you, the newest last:\n{printed}",
            f"Your last moves:\n{last}",
            "The screen now:\n" + "\n".join(rows),
            f"The cursor is in line {screen.row + 1}, column {screen.column + 1}, at '{where}'. The program waits for "
            f"{waits} there.",
        ])  # fmt: skip


def invoice(rng: random.Random, tag: str) -> dict[str, Any]:
    goods = rng.sample(GOODS, rng.randint(1, 4))
    return {
        "account_number": rng.choice([*accounts()]), REFERENCE: tag, "order": str(rng.randint(10_000, 99_999)),
        "date": f"2026-12-{rng.randint(1, 28):02}",
        "lines": [{"product": p, "description": d, "quantity": rng.randint(1, 9), "unit_price": price,
                   "discount": rng.choice(["0", "5", "10", "12.5"])} for p, d, price in goods],
        "shipping": rng.choice(["0", "60.00", "85.50", "120.00"]),
    }  # fmt: skip


def judge(state: str, wanted: dict[str, Any], held: list[dict[str, Any]]) -> str:
    """What became of one invoice, by the files of ACAS alone."""
    ours = [h for h in held if h["reference"] == wanted[REFERENCE] or h["order"] == wanted["order"]]
    books = "missing" if not ours else "twice" if len(ours) > 1 else "right" if same(wanted, ours[0]) else "wrong"
    return f"{state}, {books}"


def main() -> None:
    options = argparse.ArgumentParser()
    for name in ("address", "printer", "books", "out"):
        options.add_argument(name)
    options.add_argument("--companies", type=int, default=8)
    options.add_argument("--each", type=int, default=6)
    options.add_argument("--arms", default="ghostapi,alone")
    options.add_argument("--run", default="a", help="part of the company names, new for each run")
    given = options.parse_args()
    address, printer = [(a.rpartition(":")[0], int(a.rpartition(":")[2])) for a in (given.address, given.printer)]
    way = json.loads((Path(__file__).parents[2] / "backend/src/ghostapi/demo/way.json").read_text())
    companies: dict[str, Company] = {}

    def receive(job: bytes) -> None:
        named = JOB_NAME.match(job)
        if named and (company := companies.get(named[1].decode())):
            company.printed(job[named.end() :])

    server = PrinterServer(receive, *printer)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def work(arm: str, number: int) -> list[dict[str, Any]]:
        rng = random.Random(SEED + number)  # both get the same invoices and the same faults
        faults = FAULTS * (given.each // len(FAULTS))
        rng.shuffle(faults)
        company = companies.setdefault(f"{arm}{given.run}{number}", Company(f"{arm}{given.run}{number}", address))
        clerk = GhostAPI(company, way) if arm == "ghostapi" else ModelAlone(company, Model.from_env())
        done = []
        for n, kind in enumerate(faults):
            wanted = invoice(rng, f"R{number:02}{n:03}")
            company.fault = Fault(kind, wanted, rng)
            before, begun = clerk.tokens, time.monotonic()
            state, reference, said = clerk.enter(n, wanted)  # without an answer from the model there is no score
            wanted[REFERENCE] = reference
            done.append({"arm": arm, "company": number, "fault": kind, "happened": company.fault.over, "state": state,
                         "said": said, "seconds": round(time.monotonic() - begun, 1), "tokens": clerk.tokens - before,
                         "wanted": wanted})  # fmt: skip
            print(arm, number, n, kind, "->", state, f"{done[-1]['seconds']} s", said[:100], flush=True)
        held = invoices(Path(given.books) / f"co-{company.name}" / "invoice.dat")
        for entry in done:
            entry["result"] = judge(entry["state"], entry["wanted"], held)
        return done

    with ThreadPoolExecutor(given.companies * 2) as pool:
        jobs = [pool.submit(work, arm, n) for arm in given.arms.split(",") for n in range(given.companies)]
        entries = [entry for job in jobs for entry in job.result()]
    server.shutdown()
    Path(given.out).write_text(json.dumps(entries, indent=1) + "\n")
    for arm in given.arms.split(","):
        mine = [e for e in entries if e["arm"] == arm]
        print(f"\n{arm}: {len(mine)} invoices, {sum(e['tokens'] for e in mine) / len(mine):.0f} tokens and "
              f"{sum(e['seconds'] for e in mine) / len(mine):.1f} s each")  # fmt: skip
        for (kind, result), count in sorted(Counter((e["fault"], e["result"]) for e in mine).items()):
            print(f"  {count:3} {kind}: {result}")
        print("  in all:", dict(Counter(e["result"] for e in mine)))


if __name__ == "__main__":
    main()
