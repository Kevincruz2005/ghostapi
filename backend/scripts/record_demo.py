"""Record the demo workspace by really doing it: print, let the agents learn, confirm, and keep the result.

Usage: uv run python scripts/record_demo.py MEDIBILL_DIR GNUCASH_CORPUS   (needs the GHOSTAPI_LLM_* settings)
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from ghostapi import demo
from ghostapi.capture import page_from_job
from ghostapi.llm import Model
from ghostapi.service import Service
from ghostapi.store import Store

OUT = Path(demo.__file__).parent
KEEP = ("page", "layout", "entry", "event", "saved_test", "remark")
OFFERED = 14


def keep(source: Path, target: Path) -> None:
    """Store a job. PDFs lose the letters their fonts do not use, which makes them thirty times smaller."""
    if target.exists():  # Ghostscript writes the time into a PDF, so making it again would only add noise
        return
    if source.suffix != ".pdf":
        shutil.copy(source, target)
        return
    shrink = ["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite"]
    subprocess.run([*shrink, f"-sOutputFile={target}", source], check=True)
    before, after = (page_from_job(p.read_bytes()).text() for p in (source, target))
    assert before == after, source


def main(medibill: Path, corpus: Path) -> None:
    jobs = OUT / "jobs"
    jobs.mkdir(exist_ok=True)
    service = Service(Store(), Model.from_env())
    service.open("seed", demo.customers())
    files: dict[int, str] = {}
    learned = {
        "medibill": sorted(medibill.glob("*.prn"))[:8],
        "gnucash": sorted((corpus / "learn/pdf").glob("easy_*.pdf"))[:10],
    }
    for program, paths in learned.items():
        for path in paths:
            number, _ = service.receive("seed", program, path.read_bytes())
            files[number] = f"{program}-{path.name}"
            keep(path, jobs / files[number])
        assert service.wait_until_idle(300)
        for page in service.store.find("page", workspace="seed", program=program, status="proposed"):
            if service.store.one("page", id=page["id"])["status"] == "proposed":  # type: ignore[index]
                service.resolve("seed", page["id"], "file")
        assert service.wait_until_idle(60)
    seed = {}
    for table in KEEP:
        rows = service.store.find(table, workspace="seed")
        for row in rows:
            row.pop("workspace")
            if table == "page":
                row.pop("job")
                row["file"] = files[row["id"]]
        seed[table] = rows
    (OUT / "seed.json").write_text(json.dumps(seed, separators=(",", ":"), default=str) + "\n")
    offer(corpus / "test", {row["key"] for row in seed["entry"]} | {number_of(row) for row in seed["page"]})
    for row in seed["page"]:
        print(row["id"], row["program"], row["status"], [p["message"] for p in row["problems"]][:1])
    print([(x["program"], x["trusted"], len(x["laws"])) for x in seed["layout"]])


def number_of(page: dict[str, Any]) -> str:
    return page["record"].get("invoice_number", "")


def offer(test: Path, taken: set[str]) -> None:
    """Choose invoices for visitors to print. Their numbers must be new to the desk, or they would count as repeats."""
    answers = json.loads((test / "answers.json").read_text())
    tampered = {t["page"]: t["change"] for t in json.loads((test / "tampered.json").read_text())}
    offered = []
    for answer in (a for a in answers if a["invoice_number"] not in taken):
        page = f"easy_{answer['invoice_number']}"
        choices = [("", test / "pdf" / f"{page}.pdf")]
        if page in tampered:
            choices.append((tampered[page], test / "tampered/pdf" / f"{page}.pdf"))
        for change, path in choices[-1:] if len(offered) % 4 == 3 else choices[:1]:
            name = f"{answer['invoice_number'].lower()}{'-' + change.replace('_', '-') if change else ''}"
            keep(path, OUT / "jobs" / f"{name}.pdf")
            told = {"customer": answer["customer_name"], "total": answer["total"], "note": answer["note"]}
            offered.append(
                {"name": name, "number": answer["invoice_number"], "change": change.replace("_", " "), **told}
            )
        if len(offered) == OFFERED:
            break
    (OUT / "samples.json").write_text(json.dumps(offered, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
