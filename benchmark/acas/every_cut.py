"""What if it stops at exactly this key? One invoice for every key that GhostAPI sends, and for every way to stop there.

- line: the line drops right before or right after the key.
- twice: the line drops when the invoice has just been saved, and again right before or after each key of the look-up
  that follows.
- process: GhostAPI itself is killed right before or after the key, and is started again.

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
from ghostapi.practice import Way
from ghostapi.program import JOB_NAME
from ghostapi.route import Step
from ghostapi.store import Store
from ghostapi.terminal import Terminal

AT_ONCE = 16
LINES = 2  # in every invoice, so that each one takes the same keys
WAY = Path(__file__).parents[2] / "backend/src/ghostapi/demo/way.json"
Cut = tuple[int, bool]  # the number of a key, and whether it still arrives
spawn = multiprocessing.get_context("spawn")


class Counting(Terminal):
    """Counts the keys of all sessions of one entry together, and stops at some of them."""

    def __init__(
        self, company: Company, watch: Any, keys: list[int], cuts: list[Cut], stop: Callable[[Terminal], None]
    ):
        self.keys, self.cuts, self.stop = keys, cuts, stop
        super().__init__(company.address, watch or (lambda screen: None), company.name)

    def send(self, keys: str) -> None:
        number = len(self.keys)
        self.keys.append(number)
        if (number, False) in self.cuts:
            self.stop(self)
        super().send(keys)
        if (number, True) in self.cuts:
            self.stop(self)


def enter(company: Company, wanted: dict[str, Any], cuts: list[Cut], stop: Callable[[Terminal], None],
          store: Store | None = None) -> tuple[str, int]:  # fmt: skip
    """Enter one invoice, or go on with it if GhostAPI has been killed. Returns what is said about it and the keys."""
    keys: list[int] = []
    company.line = lambda watch=None: Counting(company, watch, keys, cuts, stop)  # type: ignore[method-assign]
    clerk = GhostAPI(company, json.loads(WAY.read_text()), store)
    if unfinished := clerk.typist.resume():
        clerk.typist.work(*unfinished[0])
    row = clerk.store.one("request", workspace="w")
    if row is None:
        clerk.enter(0, wanted)
        row = clerk.store.one("request", workspace="w")
    assert row
    wanted[REFERENCE] = row["wanted"][REFERENCE]
    return row["state"], len(keys)


def in_a_process(name: str, address: tuple[str, int], wanted: dict[str, Any], cuts: list[Cut], data: str,
                 pages: Any, answer: Any) -> None:  # fmt: skip
    """GhostAPI as a process of its own, which can be killed like any other."""
    company = Company(name, address)
    threading.Thread(target=lambda: [company.takes(job) for job in iter(pages.get, None)], daemon=True).start()
    state, _ = enter(company, wanted, cuts, lambda line: os.kill(os.getpid(), signal.SIGKILL), Store(data))
    answer.put((state, wanted[REFERENCE]))


def main() -> None:
    address, printer = [(a.rpartition(":")[0], int(a.rpartition(":")[2])) for a in sys.argv[1:3]]
    books, out, run = Path(sys.argv[3]), Path(sys.argv[4]), f"{int(time.time()) % 10**6}"
    companies: dict[str, Company] = {}

    def receive(job: bytes) -> None:
        if (named := JOB_NAME.match(job)) and (company := companies.get(named[1].decode())):
            company.takes(job[named.end() :])

    server = PrinterServer(receive, *printer)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def one(kind: str, cuts: list[Cut]) -> dict[str, Any]:
        name = f"cut{run}{kind}" + "".join(f"{number}{'after' if arrives else 'before'}" for number, arrives in cuts)
        company = companies[name] = Company(name, address)
        wanted = invoice(random.Random(SEED + sum(number for number, _ in cuts)), "")
        wanted["lines"] = (wanted["lines"] * LINES)[:LINES]
        if kind != "process":
            state, keys = enter(company, wanted, cuts, Terminal.hang_up)
        else:
            keys = 0
            with TemporaryDirectory() as folder:
                for now in (cuts, []):  # killed, and started again
                    # New queues each time: a process that is killed can take the lock of its queue with it.
                    pages, answer = spawn.Queue(), spawn.Queue()
                    company.takes = pages.put
                    process = spawn.Process(
                        target=in_a_process, args=(name, address, wanted, now, f"{folder}/data.db", pages, answer)
                    )
                    process.start()
                    process.join()  # its answer is small enough not to wait for a reader
                    assert process.exitcode == (-signal.SIGKILL if now else 0)
                    if not now:
                        state, wanted[REFERENCE] = answer.get()
        held = invoices(books / f"co-{name}" / "invoice.dat")
        return {"kind": kind, "cuts": cuts, "keys": keys, "result": judge(state, wanted, held)}

    enter_way = Way.model_validate_json(WAY.read_text()).enter
    keys = one("measured", [])["keys"]
    saves = count(enter_way.before) + LINES * count(enter_way.line) + count(enter_way.after)  # 0 opens the session
    saved = (saves + 1, False)  # the invoice is in the books, and the line drops before the next key
    look_up = one("measured", [saved])["keys"] - saves - 2
    sides = (False, True)
    jobs = [(kind, [(n, side)]) for kind in ("line", "process") for n in range(keys) for side in sides]
    jobs += [("twice", [saved, (saves + 2 + n, side)]) for n in range(look_up) for side in sides]
    print(f"{keys} keys for one invoice, {look_up} for a look-up, {len(jobs)} places to stop", flush=True)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda job: one(*job), jobs))
    server.shutdown()
    out.write_text(json.dumps(results) + "\n")
    for (kind, result), number in sorted(Counter((r["kind"], r["result"]) for r in results).items()):
        print(f"{number:4} {kind}: {result}")


def count(steps: list[Step]) -> int:
    """How many times something is sent for these steps: what goes into a field, and the key after it."""
    return sum((not step.keep) + bool(step.key) for step in steps)


if __name__ == "__main__":
    main()
