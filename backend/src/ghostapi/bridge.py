"""Carry what one old program printed into another one, and compare the papers of both.

filed page of the first program -> put into the words of the second -> entered exactly once -> both papers compared
                                -> a person, if something on it has no place in the second program

An agent says once which value goes where, and code does the rest. It enters a few pages on a practice copy and finds
which amounts are the same on both papers. A person approves the result, with a list of what is not carried. An amount
can never be on that list, and what was the same on every page so far has to stay the same, because nobody has seen yet
what another value would mean.
"""

import json
import logging
import threading
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from itertools import islice
from typing import Any

from pydantic import BaseModel

from .enter import FROM_PAGE, REFERENCE, Full, Refused
from .explore import CannotFind
from .llm import Asks, ModelError
from .practice import Way
from .program import Program
from .reader import Layout, Reading
from .route import DoesNotFit, OffRoute, Wanted
from .service import Service, key_of, reader_of
from .store import now
from .terminal import LineDropped

log = logging.getLogger(__name__)

MIN_PAGES = 3  # of the first program, before an agent is asked
SAMPLES = 20
REHEARSED = 3  # pages that are entered on the practice copy, to see which amounts agree
TRIES = 4
CENT = Decimal("0.01")
IN_LINE = "lines."

Record = dict[str, Any]
Tables = dict[str, dict[str, str]]

INSTRUCTIONS = """One program printed a document. The same document has to be entered into a second program. You say
which value goes where. Code will carry the values, so give only names, never values you made up.

- "page": where each value of the second program comes from. "lines": the same for each value of one line.
  For each give `to` (the name in the second program) and one of these two, with null for the other:
  `printed` (the name of a printed value of the first program), or
  `always` (a text that is typed every time, only if the first program prints nothing like it, such as "0" for a cost
  that it does not know).
  If the second program wants a code or number for something that is printed as text, give `printed` and also `table`,
  the name of the list in which that text stands.
- Names of values in lines always begin with "lines.", also in "lines".
- The number that the first program gave the document has to be carried in "page", so that people find the document in
  the second program. It matters more than a reference that somebody else gave it.
"""


class CannotCarry(Exception):
    """This page has something that the second program cannot be told."""


class Take(BaseModel):
    to: str
    printed: str | None
    table: str | None
    always: str | None


class Answer(BaseModel):
    page: list[Take]
    lines: list[Take]


class Plan(Answer):
    """An answer that code has checked, and what code found out about the rest."""

    sums: dict[str, list[str]] = {}  # an amount that is not carried -> the same one on the paper of the second program
    required: dict[str, str] = {}  # what never varied and is not carried
    left_out: list[str] = []

    def used(self) -> set[str | None]:
        return {take.printed for take in [*self.page, *self.lines]}


class Between(BaseModel):
    """What people say about two programs that GhostAPI should connect."""

    source: str  # the program that prints
    document: str = "invoice"
    tables: Tables = {}  # lists such as customer -> account number


def _names(layout: Layout) -> dict[str, str]:
    """Every value on the paper with its kind."""
    columns = layout.table.columns if layout.table else []
    return {f.name: f.kind for f in layout.fields} | {f"{IN_LINE}{c.name}": c.kind for c in columns}


def _values(record: Record, name: str) -> list[Any]:
    if name.startswith(IN_LINE):
        return [row.get(name.removeprefix(IN_LINE)) for row in record.get("lines") or []]
    return [record.get(name)]


def carry(plan: Plan, tables: Tables, record: Record) -> Wanted:
    """The document in the words of the second program."""
    for name, usual in plan.required.items():
        for value in _values(record, name):
            if str(value) != usual:
                shown = "blank" if value is None else f"'{value}'"
                raise CannotCarry(f"{name} is {shown}, but the other program was only taught '{usual}'")
    wanted: Wanted = {take.to: _value(take, record, tables) for take in plan.page}
    if plan.lines:
        wanted["lines"] = [{take.to: _value(take, row, tables) for take in plan.lines} for row in record["lines"]]
    return wanted


def _value(take: Take, printed: Record, tables: Tables) -> str:
    if take.printed is None:
        return take.always or ""
    value = printed.get(take.printed.removeprefix(IN_LINE))
    if value is None:
        raise CannotCarry(f"{take.printed} is not printed")
    if take.table is None:
        return str(value)
    if str(value) not in tables[take.table]:
        raise CannotCarry(f"'{value}' is not in the list '{take.table}'")
    return tables[take.table][str(value)]


def differences(plan: Plan, first: Record, second: Record) -> list[str]:
    """Amounts that the two papers do not agree on. Everything that was typed has been compared by itself."""
    return [
        f"{name} is {_told(first, name)} on the first paper, and {other} is {_told(second, other)} on this one"
        for name, others in plan.sums.items() for other in others if not _agree(first, name, second, other)
    ]  # fmt: skip


def _agree(first: Record, name: str, second: Record, other: str) -> bool:
    """Programs round at different places, so an amount may be off by a cent for every time that it was rounded."""
    allowed = CENT if name.startswith(IN_LINE) else CENT * (len(first.get("lines") or []) + 1)
    here, there = _values(first, name), _values(second, other)
    return len(here) == len(there) and all(
        a is not None and b is not None and abs(Decimal(str(a)) - Decimal(str(b))) <= allowed
        for a, b in zip(here, there, strict=True)
    )


def _told(record: Record, name: str) -> str:
    return ", ".join("blank" if value is None else str(value) for value in _values(record, name))


def checked(answer: Answer, layout: Layout, way: Way, tables: Tables, records: list[Record]) -> tuple[Plan, list[str]]:
    """What code finds out about an answer before anything is typed, and everything that is wrong with it."""
    first, faults, example = _names(layout), [], way.example
    row = (example.get("lines") or [{}])[0]
    for part, takes, shown in (("page", answer.page, example), ("lines", answer.lines, row)):
        needed = sorted(set(way.links.page if part == "page" else way.links.line) - {REFERENCE})
        if sorted(t.to for t in takes) != needed:
            faults.append(f"`to` in '{part}' has to be each of these once, and nothing else: {', '.join(needed)}")
        for take in takes:
            name = take.printed or ""
            if (take.printed is None) == (take.always is None):
                faults.append(f"'{take.to}' needs either `printed` or `always`")
            elif take.printed is not None and (name not in first or name.startswith(IN_LINE) != (part == "lines")):
                faults.append(f"'{name}' is not a printed value in '{part}'")
            elif take.table is not None and take.table not in tables:
                faults.append(f"There is no list '{take.table}'")
            elif name and _is_day(shown.get(take.to)) != (first[name] == "date"):
                faults.append(f"'{take.to}' and '{name}' are not both a date")
    plan = Plan(**answer.model_dump())
    for name, kind in first.items():
        if name in plan.used() or kind == "money":
            continue
        seen = {str(v) for r in records for v in _values(r, name)}
        if len(seen) == 1 and kind != "date":
            plan.required[name] = seen.pop()
        else:
            plan.left_out.append(name)
    for record in [] if faults else records:
        try:
            carry(plan, tables, record)
        except CannotCarry as error:
            faults.append(f"{error} on one of the pages")
    return plan, list(dict.fromkeys(faults))


def _is_day(value: Any) -> bool:
    try:
        return bool(date.fromisoformat(str(value)))
    except ValueError:
        return False


def compared(plan: Plan, layout: Layout, way: Way, papers: list[tuple[Record, Record]]) -> list[str]:
    """Find where the second program prints each amount that is not carried. Returns what is wrong if one is nowhere."""
    theirs = [name for name, kind in _names(way.reader.layout).items() if kind == "money"]
    for name, kind in _names(layout).items():
        if kind == "money" and name not in plan.used():
            alike = [t for t in theirs if t.startswith(IN_LINE) == name.startswith(IN_LINE)]
            plan.sums[name] = [t for t in alike if all(_agree(a, name, b, t) for a, b in papers)]
    return [f"No amount on the second paper is the same as '{name}'" for name, same in plan.sums.items() if not same]


def suggest(agent: Asks, layout: Layout, way: Way, tables: Tables, records: list[Record],
            rehearse: Callable[[Wanted], Record]) -> Plan:  # fmt: skip
    """Ask what goes where, until code finds nothing wrong and the papers of a few practice entries agree."""
    question = {
        "printed by the first program": {"values": _names(layout), "examples": records[:MIN_PAGES]},
        "lists": {name: dict(list(table.items())[:3]) for name, table in tables.items()},
        "wanted by the second program": {
            "page": sorted(set(way.links.page) - {REFERENCE}), "lines": sorted(way.links.line),
            "example": {name: value for name, value in way.example.items() if name != REFERENCE},
        },
    }  # fmt: skip
    messages = [
        {"role": "system", "content": INSTRUCTIONS},
        {"role": "user", "content": json.dumps(question, default=str)},
    ]
    faults: list[str] = []
    number = next((n for n in _names(layout) if records[0].get(n) == key_of(records[0])), None)
    for attempt in range(TRIES):
        answer = agent.ask(Answer, messages)
        plan, faults = checked(answer, layout, way, tables, records)
        if number in plan.left_out and attempt == 0:  # after that it may be that the second program has no place for it
            faults.append(f"'{number}' should be carried. It is the number that people look for in the second program")
        if not faults:
            some = records[:REHEARSED]
            papers = [(r, rehearse(carry(plan, tables, r) | {REFERENCE: "PRACTICE"})) for r in some]
            faults = compared(plan, layout, way, papers)
        if not faults:
            return plan
        messages += [
            {"role": "assistant", "content": answer.model_dump_json()},
            {"role": "user", "content": "Code found these faults. Correct them:\n" + "\n".join(faults)},
        ]
    raise Refused(f"The agent found no way to connect the two programs. {faults[0]}")


class Bridge:
    def __init__(self, service: Service, program: Program, between: Between):
        self.service, self.program, self.between = service, program, between
        self.learning: set[str] = set()
        self._lock = threading.Lock()
        service.filed = self.carry_all
        program.finished = self.carry_all
        program.alone = False
        program.typist.compare = self._compare

    def row(self, workspace: str) -> dict[str, Any] | None:
        return self.service.store.one("bridge", workspace=workspace, source=self.between.source)

    def learn(self, workspace: str) -> None:
        """Let an agent say what means the same in both programs, in the background."""
        if workspace in self.learning:
            raise Refused("An agent is at work on it already")
        way = self.program.typist.way(workspace, self.program.name)
        entries = self.service.store.find("entry", "id DESC", workspace=workspace, document=self.between.document)
        entries = list(islice((e for e in entries if self._is_ours(e)), SAMPLES))
        if len(entries) < MIN_PAGES:
            raise Refused(f"File at least {MIN_PAGES} pages of the first program before")
        page = self.service.store.one("page", id=entries[0]["page"])
        layout = self.service.store.one("layout", id=page["layout"]) if page else None
        assert layout
        self.learning.add(workspace)
        self.service.start(self._learn, workspace, reader_of(layout).layout, way, [e["record"] for e in entries])

    def _learn(self, workspace: str, layout: Layout, way: Way, records: list[Record]) -> None:
        try:
            plan = suggest(self.service.agent(workspace), layout, way, self.between.tables, records,
                           lambda wanted: self.program.rehearse(workspace, wanted))  # fmt: skip
            self.keep(workspace, plan)
            self._tell(workspace, "Found out what goes where, and the papers agree. A person has to approve it")
        except (Refused, CannotFind, ModelError, LineDropped, OffRoute, DoesNotFit, OSError) as error:
            self._tell(workspace, f"Could not connect the two programs. {error}")
        finally:
            self.learning.discard(workspace)

    def _tell(self, workspace: str, what: str) -> None:
        self.service.store.add("event", workspace=workspace, at=now(), who="bridge", what=what)

    def keep(self, workspace: str, plan: Plan, approved: bool = False) -> None:
        store = self.service.store
        with store.together():
            store.remove("bridge", workspace=workspace, source=self.between.source)
            store.add("bridge", workspace=workspace, source=self.between.source, plan=plan.model_dump(), created=now())
        if approved:
            self.approve(workspace)

    def approve(self, workspace: str) -> None:
        """From now on. What was filed before may have been entered by hand already."""
        row = self.row(workspace)
        if not row:
            raise Refused("There is nothing to approve yet")
        if row["approved"]:
            return  # pages may still be on their way
        entries = self.service.store.find("entry", "id DESC", 1, workspace=workspace)
        self.service.store.change("bridge", {"workspace": workspace, "source": self.between.source}, approved=1,
                                  since=entries[0]["id"] if entries else 0)  # fmt: skip

    def carry_all(self, workspace: str) -> None:
        """Bring every page across that was filed since the last time."""
        with self._lock:
            row, store = self.row(workspace), self.service.store
            if not row or not row["approved"]:
                return
            for entry in store.find("entry", "id", workspace=workspace, document=self.between.document):
                if entry["id"] <= row["since"]:
                    continue
                try:
                    if self._is_ours(entry):
                        self._carry(row, entry)
                except Full:  # it goes on as soon as another one is finished
                    return
                store.change("bridge", {"id": row["id"]}, since=entry["id"])

    def _carry(self, row: dict[str, Any], entry: dict[str, Any]) -> None:
        """Doing this twice is harmless, because the key of the request is the page."""
        store, workspace = self.service.store, row["workspace"]
        request, problem = None, ""
        try:
            wanted = carry(Plan.model_validate(row["plan"]), self.between.tables, entry["record"])
            request = self.program.enter(workspace, f"{FROM_PAGE}{entry['id']}", wanted, page=True)["id"]
        except Full:
            raise
        except (CannotCarry, Refused) as error:
            problem = str(error)
            self._tell(workspace, f"{entry['key']} is not entered into the other program: {problem}")
        with store.together():
            store.remove("carried", workspace=workspace, entry=entry["id"])
            store.add("carried", workspace=workspace, entry=entry["id"], request=request, problem=problem)

    def again(self, workspace: str, entry: int) -> None:
        """Somebody has seen to it, for example added a customer to a list."""
        with self._lock:
            waiting = self.service.store.one("carried", workspace=workspace, entry=entry, request=None)
            row, found = self.row(workspace), self.service.store.one("entry", workspace=workspace, id=entry)
            if not waiting or not row or not found:
                raise Refused("This page does not wait for a person")
            self._carry(row, found)

    def resume(self) -> None:
        for row in self.service.store.find("bridge", source=self.between.source, approved=1):
            self.carry_all(row["workspace"])

    def _is_ours(self, entry: dict[str, Any]) -> bool:
        page = self.service.store.one("page", id=entry["page"])
        return page is not None and page["program"] == self.between.source

    def _compare(self, request: dict[str, Any], reading: Reading) -> list[str]:
        """What the paper of the second program says differently, for a request that came from a page."""
        if not request["key"].startswith(FROM_PAGE):
            return []
        store, workspace = self.service.store, request["workspace"]
        row = self.row(workspace)
        entry = store.one("entry", workspace=workspace, id=int(request["key"].removeprefix(FROM_PAGE)))
        if not row or not entry:
            return ["The first paper is not there any more"]
        return differences(Plan.model_validate(row["plan"]), entry["record"], reading.record())
