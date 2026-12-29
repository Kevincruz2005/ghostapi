"""From one old program into another: what GnuCash prints has to be in the books of ACAS once, with every value right.

GhostAPI gets the print files of GnuCash and nothing else. Every invoice meets one of the faults of entering.py on its
way into ACAS. Then come pages that were changed after printing, and none of them may reach ACAS. The model is only
there for free text that nobody has judged before, such as a new address. GnuCash's book says what is right, and the
invoice file of ACAS says what became of it.

Usage: uv run --project ../../backend python from_gnucash.py ADDRESS PRINTER BOOKS CORPUS OUT.json
CORPUS is made by `../gnucash/build.sh CORPUS 96 SEED en_IN.utf8 garage.py` and `../gnucash/tamper.py CORPUS`.
"""

import json
import random
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from books import invoices
from entering import FAULTS, SEED, Company, Fault, judge

from ghostapi import demo
from ghostapi.bridge import Between, Bridge
from ghostapi.capture import PrinterServer
from ghostapi.enter import OPEN, REFERENCE
from ghostapi.llm import Model
from ghostapi.program import JOB_NAME, Program
from ghostapi.service import Service
from ghostapi.store import Store

COMPANIES = 8
LONGEST = 240  # seconds for one company


def main() -> None:
    address, printer = [(a.rpartition(":")[0], int(a.rpartition(":")[2])) for a in sys.argv[1:3]]
    books, corpus, out = Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])
    service = Service(Store(), Model.from_env())
    program = Program(service, "acas", address, shared=True)
    bridge = Bridge(service, program, Between(source=demo.GARAGE, tables=demo.tables()))
    answers = json.loads((corpus / "answers.json").read_text())
    unchanged = answers[: COMPANIES * len(FAULTS)]
    others = {answer["invoice_number"] for answer in answers[len(unchanged) :]}
    changed = [t for t in json.loads((corpus / "tampered.json").read_text())
               if t["expect"] == "hold" and t["page"].startswith("easy_") and t["page"][5:] in others]  # fmt: skip
    desks = [f"run {time.time()} company {n}" for n in range(COMPANIES)]
    companies = {desk: Company(program._company(desk), address) for desk in desks}
    named = {company.name: company for company in companies.values()}
    program.typist.connect = lambda desk, watch: companies[desk].line(watch)

    def receive(job: bytes) -> None:
        if (name := JOB_NAME.match(job)) and (company := named.get(name[1].decode())):
            company.takes = program.printed
            company.printed(job)

    server = PrinterServer(receive, *printer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = []

    def work(number: int, desk: str) -> None:
        demo.teach(program, desk)
        demo.connect(bridge, desk)
        company, rng = companies[desk], random.Random(SEED + number)
        faults = rng.sample(FAULTS, len(FAULTS))
        rows = []
        for fault, answer in zip(faults, unchanged[number::COMPANIES], strict=True):
            order = {name: answer[name] for name in ("account_number", "lines")}
            order |= {"order": answer["invoice_number"], "date": answer["invoice_date"], "shipping": "0"}
            company.fault, begun = Fault(fault, order, rng), time.monotonic()
            page, _ = service.receive(desk, demo.GARAGE, (corpus / f"pdf/easy_{order['order']}.pdf").read_bytes())
            state, reference = finished(desk, page)
            rows.append({"company": number, "fault": fault, "happened": company.fault.over, "state": state,
                         "wanted": order | {REFERENCE: reference},
                         "seconds": round(time.monotonic() - begun, 1)})  # fmt: skip
        company.fault = Fault("nothing", order, rng)
        for entry in changed[number::COMPANIES]:
            job = (corpus / f"tampered/pdf/{entry['page']}.pdf").read_bytes()
            state, reference = finished(desk, service.receive(desk, demo.GARAGE, job)[0])
            order = {REFERENCE: reference, "order": entry["page"][5:]}
            rows.append({"company": number, "fault": f"changed: {entry['change']}", "state": state, "wanted": order})
        held = invoices(books / f"co-{company.name}" / "invoice.dat")
        for row in rows:
            row["result"] = judge(row["state"], row["wanted"], held)
        results.extend(rows)

    def finished(desk: str, page: int) -> tuple[str, str]:
        """What became of a page: `held` before it reached the other program, or the state of its request."""
        end = time.monotonic() + LONGEST
        while time.monotonic() < end:
            time.sleep(0.1)
            row = service.store.one("page", id=page)
            if row and row["status"] not in ("new", "filed"):
                return "held", ""
            entry = service.store.one("entry", workspace=desk, page=page)
            carried = entry and service.store.one("carried", workspace=desk, entry=entry["id"])
            if carried and carried["request"] is None:
                return "person", ""
            request = carried and service.store.one("request", id=carried["request"])
            if request and request["state"] not in OPEN:
                return request["state"], request["wanted"][REFERENCE]
        return "unfinished", ""

    threads = [threading.Thread(target=work, args=pair) for pair in enumerate(desks)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    server.shutdown()
    out.write_text(json.dumps(results, indent=1) + "\n")
    for (fault, result), count in sorted(Counter((r["fault"], r["result"]) for r in results).items()):
        print(f"{count:4} {fault}: {result}")
    seconds = [r["seconds"] for r in results if "seconds" in r]
    print(f"{sum(seconds) / len(seconds):.1f} s for each invoice, from the print file to the proof")
    print(f"{sum(w['tokens'] for w in service.store.find('workspace'))} tokens for all {len(results)} pages")


if __name__ == "__main__":
    main()
