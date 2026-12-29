"""Record how GnuCash and ACAS are connected in the demo, by really doing it: print, learn, and ask what goes where.

Usage: uv run python scripts/record_bridge.py GARAGE_CORPUS TERMINAL PRINTER   (needs the GHOSTAPI_LLM_* settings)
TERMINAL is host:port of ACAS, and PRINTER is where it sends its pages, as in benchmark/acas.
"""

import json
import sys
import threading
import time
from pathlib import Path

from record_demo import keep

from ghostapi import demo
from ghostapi.bridge import Between, Bridge
from ghostapi.capture import PrinterServer, page_from_job
from ghostapi.enter import OPEN, REFERENCE
from ghostapi.llm import Model
from ghostapi.program import Program
from ghostapi.reader import Reader, apply
from ghostapi.service import Service, reader_of
from ghostapi.store import Store

OUT = Path(demo.__file__).parent
LEARN = 10
OFFERED = 6


def main(corpus: Path, terminal: str, printer: str) -> None:
    (host, port), (printer_host, printer_port) = (a.rsplit(":", 1) for a in (terminal, printer))
    service = Service(Store(), Model.from_env())
    program = Program(service, "acas", (host, int(port)), demo.task(), shared=True)
    bridge = Bridge(service, program, Between(source=demo.GARAGE, tables=demo.tables()))
    server = PrinterServer(program.printed, printer_host, int(printer_port))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    demo.teach(program, "garage")
    for path in sorted((corpus / "learn/pdf").glob("easy_*.pdf"))[:LEARN]:
        service.receive("garage", demo.GARAGE, path.read_bytes())
    assert service.wait_until_idle(300)
    for page in service.store.find("page", workspace="garage"):
        if service.store.one("page", id=page["id"])["status"] == "proposed":  # type: ignore[index]
            service.resolve("garage", page["id"], "file")
    assert service.wait_until_idle(60)
    records = [e["record"] for e in service.store.find("entry", workspace="garage")]
    truth = {a["invoice_number"]: a["total"] for a in json.loads((corpus / "learn/answers.json").read_text())}
    assert len(records) == LEARN and all(truth[r["invoice_number"]] == r["total"] for r in records)
    bridge.learn("garage")
    assert service.wait_until_idle(120)
    print(service.store.find("event", "id DESC", 1, workspace="garage")[0]["what"])
    row, learned = service.store.one("layout", program=demo.GARAGE), bridge.row("garage")
    assert row and learned
    layout = {k: row[k] for k in ("program", "document", "reader", "laws", "protection", "approved", "trusted")}
    offer(corpus / "test", reader_of(row))
    for sample in demo.samples(garage=True):  # so that every text on them has been judged once
        service.receive("garage", demo.GARAGE, demo.sample(sample["name"]) or b"")
    assert service.wait_until_idle(60)
    for number, account in enumerate(demo.accounts()):  # and what ACAS prints about each customer
        wanted = program.task.examples[0] if program.task else {}
        wanted = {k: v for k, v in wanted.items() if k != REFERENCE} | {"account_number": account}
        program.enter("garage", f"customer {number}", wanted)
    while any(r["state"] in OPEN for r in service.store.find("request", workspace="garage")):
        time.sleep(1)
    assert service.wait_until_idle(120)
    remarks = [
        {k: v for k, v in r.items() if k != "workspace"} for r in service.store.find("remark", workspace="garage")
    ]
    recorded = {"layout": layout, "plan": learned["plan"], "remark": remarks}
    (OUT / "garage.json").write_text(json.dumps(recorded, indent=1) + "\n")
    print(json.dumps(learned["plan"]))


def offer(test: Path, reader: Reader) -> None:
    """Invoices for visitors to print, and one whose total was changed on the way."""
    offered = []
    for answer in json.loads((test / "answers.json").read_text())[:OFFERED]:
        number = answer["invoice_number"]
        sources = [("", test / "pdf" / f"easy_{number}.pdf")]
        if not offered:
            sources.append(("total", test / "tampered/pdf" / f"easy_{number}.pdf"))
        for change, source in sources:
            name = f"garage-{number.lower()}{'-' + change if change else ''}"
            target = OUT / "jobs" / f"{name}.pdf"
            keep(source, target)
            before, after = (apply(reader, page_from_job(p.read_bytes())).record() for p in (source, target))
            assert before == after, name
            told = {"customer": answer["customer_name"], "total": answer["total"], "note": ""}
            offered.append({"name": name, "number": number, "change": change, **told})
    (OUT / "garage_samples.json").write_text(json.dumps(offered, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
