"""What a visitor finds on the desk: two programs whose layouts were already learned, and pages to print."""

import json
from importlib import resources
from typing import Any

from ..bridge import Bridge, Plan
from ..practice import Way
from ..program import Program, Task
from ..store import Store, now

HERE = resources.files(__name__)
GARAGE = "gnucash-garage"  # GnuCash with the books of the garage whose accounts are in the old accounting program


def customers() -> list[str]:
    return [line.strip() for line in HERE.joinpath("customers.txt").read_text().splitlines() if line.strip()]


def samples(garage: bool = False) -> list[dict[str, str]]:
    """Invoices that GnuCash printed, for visitors to print again. Those of the garage can be entered into ACAS too."""
    return json.loads(HERE.joinpath("garage_samples.json" if garage else "samples.json").read_text())


def sample(name: str) -> bytes | None:
    if name not in {s["name"] for s in samples() + samples(garage=True)}:
        return None
    return HERE.joinpath("jobs", f"{name}.pdf").read_bytes()


def task() -> Task:
    """What a visitor can have entered into the old accounting program, as a colleague would explain it."""
    return Task.model_validate_json(HERE.joinpath("task.json").read_text())


def accounts() -> dict[str, str]:
    """The customers of the garage in the accounting program, by account number."""
    return json.loads(HERE.joinpath("accounts.json").read_text())


def tables() -> dict[str, dict[str, str]]:
    """What the accounting program calls the customers and the goods that GnuCash prints by name."""
    goods = json.loads(HERE.joinpath("goods.json").read_text())
    return {
        "customers": {name: number for number, name in accounts().items()},
        "goods": {text: product for text, (product, _) in goods.items()},
    }


def teach(program: Program, workspace: str) -> None:
    """Give a new desk what was learned before on a practice copy, so that a visitor can enter something at once."""
    program.service.open(workspace, [*accounts().values()])
    for remark in json.loads(HERE.joinpath("garage.json").read_text())["remark"]:  # judged once by an agent
        program.service.store.add("remark", workspace=workspace, **remark)
    program.keep(workspace, Way.model_validate_json(HERE.joinpath("way.json").read_text()), approved=True)


def connect(bridge: Bridge, workspace: str) -> None:
    """The same for the way from GnuCash into the accounting program."""
    learned = json.loads(HERE.joinpath("garage.json").read_text())
    bridge.service.store.add("layout", workspace=workspace, created=now(), **learned["layout"])
    bridge.keep(workspace, Plan.model_validate(learned["plan"]), approved=True)


def furnish(store: Store, workspace: str) -> None:
    """Copy the recorded workspace into a new one. Numbers are given out again, so references are followed."""
    seed: dict[str, list[dict[str, Any]]] = json.loads(HERE.joinpath("seed.json").read_text())
    pages: dict[int, int] = {}
    layouts: dict[int, int] = {}
    moment = now()
    with store.together():
        for row in seed["layout"]:
            old = row.pop("id")
            layouts[old] = store.add("layout", **row | {"workspace": workspace, "created": moment, "sources": []})
        for row in seed["page"]:
            old = row.pop("id")
            job = HERE.joinpath("jobs", row.pop("file")).read_bytes()
            changes = {"workspace": workspace, "received": moment, "job": job, "layout": layouts.get(row["layout"])}
            pages[old] = store.add("page", **row | changes)
        for old, row in zip(layouts, seed["layout"], strict=True):
            store.change("layout", {"id": layouts[old]}, sources=[pages[p] for p in row["sources"] if p in pages])
        for table in ("entry", "event", "saved_test", "remark"):
            for row in seed[table]:
                row.pop("id", None)
                row |= {"workspace": workspace}
                if row.get("page"):
                    row["page"] = pages[row["page"]]
                if "filed" in row:
                    row["filed"] = row["printed"] = moment
                store.add(table, **row)
