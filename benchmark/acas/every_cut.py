"""What if it stops at exactly this character? One entry for every character that GhostAPI types, and every way to stop.

- line: the line drops before a value or key is sent, or right after any of its characters.
- process: GhostAPI itself is killed there, and is started again.
- twice: the line drops when the invoice has just been saved, and drops again somewhere in the look-up that follows.

The invoice is always the same one, in new books each time. Now and then ACAS needs one more Enter after it has saved,
so the last places do not come up in every entry. Then the place is tried again, and it only counts if it really stopped.

No model is used. The books of ACAS say what became of each invoice. The arguments are those of entering.py.

Usage: uv run --project ../../backend python every_cut.py ADDRESS PRINTER BOOKS OUT.json
"""

import json
import multiprocessing
import os
import random
import signal
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from books import invoices
from entering import SEED, Company, GhostAPI, invoice, judge

from ghostapi.capture import PrinterServer
from ghostapi.enter import REFERENCE
from ghostapi.program import JOB_NAME
from ghostapi.store import Store
from ghostapi.terminal import Terminal

AT_ONCE = 16
TRIES = 6  # for a place that does not come up
LINES = 2  # in the invoice
WAY = Path(__file__).parents[2] / "backend/src/ghostapi/demo/way.json"
Cut = tuple[int, bool]  # the number of a character, and whether it still arrives
spawn = multiprocessing.get_context("spawn")


class Trace:
    """What was sent in all sessions of one entry together, and where it stops."""

    def __init__(self, cuts: list[Cut], stop: Callable[[Terminal], None]):
        self.cuts, self.stop = cuts, stop
        self.sent = self.stopped = self.saved = 0  # characters, stops, and the characters up to the key that saves
        self.places: list[Cut] = []


class Stopping(Terminal):
    def __init__(self, company: Company, watch: Any, trace: Trace):
        self.trace, self.opened = trace, False
        super().__init__(company.address, watch or (lambda screen: None), company.name)

    def send(self, keys: str) -> None:
        if not self.opened or not keys:  # the name of the company opens the session, and nothing is typed yet
            self.opened = True
            return super().send(keys)
        trace, first = self.trace, self.trace.sent
        trace.sent += len(keys)
        places = [(first, False), *((n, True) for n in range(first, trace.sent))]
        trace.places += places
        for number, arrives in places:
            if (number, arrives) in trace.cuts:
                super().send(keys[: number - first + arrives])
                trace.stopped += 1
                return trace.stop(self)
        super().send(keys)


def enter(company: Company, wanted: dict[str, Any], trace: Trace, store: Store | None = None) -> str:
    """Enter one invoice, or go on with it if GhostAPI has been killed. Returns what is said about it."""
    company.line = lambda watch=None: Stopping(company, watch, trace)  # type: ignore[method-assign]
    clerk = GhostAPI(company, json.loads(WAY.read_text()), store)
    clerk.typist.after_final = lambda _: setattr(trace, "saved", trace.saved or trace.sent)
    if unfinished := clerk.typist.resume():
        clerk.typist.work(*unfinished[0])
    row = clerk.store.one("request", workspace="w")
    if row is None:
        clerk.enter(0, wanted)
        row = clerk.store.one("request", workspace="w")
    assert row
    wanted[REFERENCE] = row["wanted"][REFERENCE]
    return row["state"]


def in_a_process(name: str, address: tuple[str, int], wanted: dict[str, Any], cuts: list[Cut], data: str,
                 pages: Any, answer: Any) -> None:  # fmt: skip
    """GhostAPI as a process of its own, which can be killed like any other."""
    company = Company(name, address)
    threading.Thread(target=lambda: [company.takes(job) for job in iter(pages.get, None)], daemon=True).start()
    state = enter(company, wanted, Trace(cuts, lambda line: os.kill(os.getpid(), signal.SIGKILL)), Store(data))
    answer.put((state, wanted[REFERENCE]))


def killed_and_started_again(company: Company, wanted: dict[str, Any], cuts: list[Cut]) -> tuple[str, bool]:
    """What is said about the invoice in the end, and whether GhostAPI really was killed at that place."""
    with TemporaryDirectory() as folder:
        for now in (cuts, []):
            # New queues each time: a process that is killed can take the lock of its queue with it.
            pages, answer = spawn.Queue(), spawn.Queue()
            company.takes = pages.put
            what = (company.name, company.address, wanted, now, f"{folder}/data.db", pages, answer)
            process = spawn.Process(target=in_a_process, args=what)
            process.start()
            process.join()  # its answer is small enough not to wait for a reader
            if process.exitcode == 0:
                state, wanted[REFERENCE] = answer.get()
                return state, not now
            assert process.exitcode == -signal.SIGKILL
    raise AssertionError("killed twice")


def main() -> None:
    address, printer = [(a.rpartition(":")[0], int(a.rpartition(":")[2])) for a in sys.argv[1:3]]
    books, out, run = Path(sys.argv[3]), Path(sys.argv[4]), f"{int(time.time()) % 10**6}"
    companies: dict[str, Company] = {}

    def receive(job: bytes) -> None:
        if (named := JOB_NAME.match(job)) and (company := companies.get(named[1].decode())):
            company.takes(job[named.end() :])

    server = PrinterServer(receive, *printer)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def one(kind: str, cuts: list[Cut]) -> tuple[dict[str, Any], Trace]:
        for attempt in range(TRIES):
            place = "".join(f"{number}{'after' if arrives else 'before'}" for number, arrives in cuts)
            name = f"cut{run}{kind}{place}{'again' * bool(attempt)}{attempt or ''}"
            company, trace = Company(name, address), Trace(cuts, Terminal.hang_up)
            companies[name] = company
            wanted = invoice(random.Random(SEED), "")
            wanted["lines"] = (wanted["lines"] * LINES)[:LINES]
            if kind == "process":
                state, stopped = killed_and_started_again(company, wanted, cuts)
            else:
                state = enter(company, wanted, trace)
                stopped = trace.stopped == len(cuts)
            result = judge(state, wanted, invoices(books / f"co-{name}" / "invoice.dat"))
            if stopped:
                return {"kind": kind, "cuts": cuts, "result": result}, trace
        raise AssertionError(f"{kind} {cuts} never came up")

    whole = one("measured", [])[1]
    saved = (whole.saved, False)  # the invoice is in the books, and the line drops before the next key
    after = one("measured", [saved])[1].places
    jobs = [(kind, [place]) for kind in ("line", "process") for place in whole.places]
    jobs += [("twice", [saved, place]) for place in after[after.index(saved) + 1 :] if place[0] > saved[0]]
    assert len(jobs) == len({str(job) for job in jobs}), "two entries at one place would share their books"
    print(f"{whole.sent} characters for one invoice, {len(jobs)} places to stop", flush=True)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda job: one(*job)[0], jobs))
    server.shutdown()
    out.write_text(json.dumps(results) + "\n")
    for (kind, result), number in sorted(Counter((r["kind"], r["result"]) for r in results).items()):
        print(f"{number:4} {kind}: {result}")


if __name__ == "__main__":
    main()
