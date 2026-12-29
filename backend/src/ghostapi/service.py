"""What happens to a page from the moment it is printed until its record is filed.

printed -> read -> checked -> filed          a trusted layout, nothing in doubt
                -> proposed -> filed         a new layout: a person confirms the first pages
                -> held -> filed or skipped  something is in doubt: a person decides
        -> learning -> read                  no layout explains the page yet
"""

import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, date, datetime
from functools import partial
from typing import Any

from .attack import protection
from .capture import page_from_job
from .decide import Decision, decide
from .enter import REFERENCE
from .laws import Law, mine
from .learn import MIN_PAGES, CannotLearn, learn, unguarded
from .llm import Answer, Asks, Model, ModelError, Silent
from .page import Page, Word
from .reader import Problem, Reader, apply, refine
from .remarks import Action, Judged, RemarkReader, Rule, free_texts, propose_rule, where_and_what
from .store import Store, now
from .values import Notation, Unreadable, read

log = logging.getLogger(__name__)

PATIENCE_ENDS = 10  # confirmed pages after which a layout without any sums is trusted all the same
PRINTER_DESK = "local"  # the workspace of everything that comes in over the printer port
TRUST_AFTER = 3  # pages of a new layout that a person confirms before it files on its own
FAMILIAR = 0.6  # share of a layout's fixed text that makes a page a changed copy of it
ALIKE = 0.5  # share of common words that puts two unknown pages together
STRANGE = {"missing wording", "missing value", "moved", "unexplained", "incomplete row", "wrong form"}
INVOICE_NEEDS = ("invoice_number", "customer_name", "invoice_date", "total")


class NotPossible(Exception):
    """A request that does not fit the state of the page or rule. The message is for the person who asked."""


SILENCE = 60.0  # seconds


class DailyLimit:
    """Tokens that all desks together may use in a day, so that a crowd cannot run up a bill."""

    def __init__(self, most: int):
        self.most, self._used, self._day = most, 0, date.min
        self.silent_until = 0.0  # after a failure nobody asks for a moment, and every desk says why
        self._lock = threading.Lock()

    def left(self) -> bool:
        with self._lock:
            return datetime.now(UTC).date() != self._day or self._used < self.most

    def add(self, tokens: int) -> None:
        with self._lock:
            today = datetime.now(UTC).date()
            self._used = tokens if today != self._day else self._used + tokens
            self._day = today


class Metered(Asks):
    """A model whose use is counted against one workspace and against the day."""

    def __init__(self, model: Model | None, store: Store, workspace: str, allowance: int, day: DailyLimit):
        self.model, self.store, self.workspace, self.allowance, self.day = model, store, workspace, allowance, day

    def why_not(self) -> str:
        """The reason why agents cannot work here now, or nothing."""
        if self.model is None:
            return "No language model is connected"
        used = self.store.one("workspace", id=self.workspace)
        visitor = self.workspace != PRINTER_DESK
        if visitor and used and used["tokens"] >= self.allowance:
            return "This workspace has used up its allowance for agent work"
        if time.monotonic() < self.day.silent_until:
            return str(Silent())
        return "" if self.day.left() else "The agents have done all the work they may do today"

    def answers(self, shape: type[Answer], messages: list[dict[str, str]], effort: str, temperature: float,
                count: int) -> list[Answer]:  # fmt: skip
        if self.model is None or self.why_not():
            raise ModelError(self.why_not())
        own = self.model.copy()
        try:
            return own.answers(shape, messages, effort, temperature, count)
        except Silent:
            self.day.silent_until = time.monotonic() + SILENCE
            raise
        finally:
            self.store.spend(self.workspace, own.usage.tokens)
            self.day.add(own.usage.tokens)


class Service:
    def __init__(self, store: Store, model: Model | None, *, allowance: int = 400_000, trust_after: int = TRUST_AFTER,
                 patience: float = 1.5, daily: int = 5_000_000):  # fmt: skip
        self.store, self.model, self.allowance, self.trust_after = store, model, allowance, trust_after
        self.patience = patience
        self.day = DailyLimit(daily)
        self._workers = ThreadPoolExecutor(8, thread_name_prefix="page")
        self._locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self._tried: dict[tuple[str, str], int] = {}  # how many alike pages the last failed learning had
        self._busy: set[tuple[str, str]] = set()
        self._trials: dict[
            tuple[str, int], dict[str, Judged]
        ] = {}  # remarks judged with a rule that was only suggested
        self.filed: Callable[[str], None] = lambda workspace: None
        self._running = 0
        self._idle = threading.Condition()

    def start(self, work: Callable[..., None], *args: Any) -> Future[None]:
        with self._idle:
            self._running += 1
        future = self._workers.submit(work, *args)
        future.add_done_callback(self._ended)
        return future

    def _ended(self, _: Future[None]) -> None:
        with self._idle:
            self._running -= 1
            self._idle.notify_all()

    def wait_until_idle(self, seconds: float) -> bool:
        """True once all background work, including work it started itself, is done."""
        with self._idle:
            return self._idle.wait_for(lambda: self._running == 0, seconds)

    # Printing

    def open(self, workspace: str, customers: list[str]) -> None:
        """Make a workspace, or add customers to one that is there."""
        with self.store.together():
            if not self.store.one("workspace", id=workspace):
                self.store.add("workspace", id=workspace, created=now())
            for name in sorted(set(customers) - self._customers(workspace)):
                self.store.add("customer", workspace=workspace, name=name)

    def receive(self, workspace: str, program: str, job: bytes) -> tuple[int, Future[None]]:
        """Accept a print job. The page is read in the background, as a printer would."""
        page = page_from_job(job)
        words = [[w.text, w.x0, w.x1, w.y, w.size, w.hidden] for w in page.words]
        number = self.store.add("page", workspace=workspace, program=program, received=now(), job=job, status="new",
                                words={"width": page.width, "height": page.height, "words": words})  # fmt: skip
        return number, self.start(self._safely, workspace, number)

    def _safely(self, workspace: str, number: int) -> None:
        try:
            self.process(workspace, number)
        except Exception:
            log.exception("page %s was not processed", number)
            problem = Problem("error", "Something went wrong while reading this page. Nothing was filed")
            self.store.change("page", {"id": number}, status="held", problems=[asdict(problem)])

    # Reading

    def process(self, workspace: str, number: int) -> None:
        with self._locks[workspace]:
            row = self._page(workspace, number)
            if row["status"] in ("filed", "skipped", "repeat"):
                return
            page = page_of(row)
            layouts = self.store.find("layout", "id DESC", workspace=workspace, program=row["program"])
            best = max(((likeness(reader_of(x), page), x["id"], x) for x in layouts), default=None, key=lambda b: b[:2])
            if best is None or best[0] < FAMILIAR:
                self.store.change("page", {"id": number}, status="learning", layout=None, problems=[], cells=[])
            else:
                self._judge(workspace, row, page, best[2])
        if unread(self._page(workspace, number)):
            self._learn_if_ready(workspace, row["program"], page)

    def _judge(self, workspace: str, row: dict[str, Any], page: Page, layout: dict[str, Any]) -> None:
        reader, laws = reader_of(layout), laws_of(layout)
        if refine(reader, apply(reader, page)):
            self.store.change("layout", {"id": layout["id"]}, reader=reader.model_dump(mode="json"))
            self._again(workspace, "ambiguous")
        remarks = self._remarks(workspace)
        try:
            decision = decide(reader, laws, page, self._customers(workspace), remarks, self._typed(workspace, page))
        except ModelError as error:
            decision = decide(reader, laws, page, self._customers(workspace))
            decision.problems.append(Problem("no agent", f"The remarks on this page could not be judged. {error}"))
        self._remember(workspace, remarks)
        self._settle(workspace, row, layout, decision)

    def _typed(self, workspace: str, page: Page) -> frozenset[str]:
        """The texts of the request that this page proves, if it carries the reference of one."""
        printed = {word.text for word in page.words}
        requests = self.store.find("request", workspace=workspace)
        wanted = [r["wanted"] for r in requests if r["wanted"][REFERENCE] in printed]
        values = [v for w in wanted for part in [w, *w.get("lines", [])] for v in part.values()]
        return frozenset(" ".join(v.split()) for v in values if isinstance(v, str))

    def _settle(self, workspace: str, row: dict[str, Any], layout: dict[str, Any], decision: Decision) -> None:
        cells = [asdict(c) for c in decision.reading.cells]
        shown = {"layout": layout["id"], "cells": cells, "record": decision.reading.record()}
        with self.store.together():
            self.store.change("page", {"id": row["id"]}, **shown)
            if decision.problems:
                problems = [asdict(p) for p in decision.problems]
                self.store.change("page", {"id": row["id"]}, status="held", problems=problems)
                self._tell(workspace, "checks", f"Held: {decision.problems[0].message}", row["id"])
            elif decision.skip_rule is not None:
                self.store.change(
                    "page", {"id": row["id"]}, status="skipped", problems=[], decided_by=f"rule {decision.skip_rule}"
                )
                self._tell(workspace, "rule", "Not filed, because an approved rule covers its remark", row["id"])
            elif layout["trusted"]:
                self._file(workspace, row["id"], layout, "GhostAPI")
            else:
                self.store.change("page", {"id": row["id"]}, status="proposed", problems=[])
                self._tell(
                    workspace, "checks", "Everything fits. Waiting for a person, as this layout is new", row["id"]
                )

    def _file(self, workspace: str, number: int, layout: dict[str, Any], by: str) -> None:
        """Hand the record to the receiving system. The same document is never filed twice."""
        page = self._page(workspace, number)
        record = page["record"]
        document, key = layout["document"], key_of(record)
        earlier = self.store.one("entry", workspace=workspace, document=document, key=key)
        if earlier is None:
            entry = {"document": document, "key": key, "page": number, "printed": page["received"], "filed": now()}
            self.store.add("entry", workspace=workspace, record=record, **entry)
            self.store.change("page", {"id": number}, status="filed", problems=[], decided_by=by)
            self._tell(workspace, "filing", f"Filed {document} {key}", number)
            self.start(self.filed, workspace)
        elif without_print_date(earlier["record"]) == without_print_date(record):
            self.store.change("page", {"id": number}, status="repeat", problems=[], decided_by=by)
            self._tell(
                workspace, "filing", f"{key} was already filed with the same values, so nothing was done", number
            )
        else:
            problem = Problem("already filed", f"{key} was already filed from page {earlier['page']} with other values")
            self.store.change("page", {"id": number}, status="held", problems=[asdict(problem)])
            self._tell(workspace, "filing", f"Held: {problem.message}", number)

    # Learning

    def _learn_if_ready(self, workspace: str, program: str, page: Page) -> None:
        """Three pages alike that no layout explains are enough to learn from, whether the program is new or changed."""
        job = (workspace, program)
        with self._locks[workspace]:
            count = len(self._alike(workspace, program, page))
            if count < MIN_PAGES or count <= self._tried.get(job, 0) or job in self._busy:
                return
            self._busy.add(job)
        self.start(self._learn, workspace, program, page)

    def learning(self, workspace: str) -> list[str]:
        """The programs whose pages agents are describing right now."""
        return sorted(program for desk, program in list(self._busy) if desk == workspace)

    def _alike(self, workspace: str, program: str, page: Page) -> list[dict[str, Any]]:
        """Pages that nobody could read yet and that look like this one."""
        printed = self.store.find("page", workspace=workspace, program=program)
        odd = [r for r in printed if unread(r)]
        return [r for r in odd if common(page, page_of(r)) >= ALIKE]

    def _learn(self, workspace: str, program: str, page: Page) -> None:
        job = (workspace, program)
        time.sleep(self.patience)  # the rest of the stack may still be printing
        rows = self._alike(workspace, program, page)
        numbers = [r["id"] for r in rows]
        try:
            pages = [page_of(r) for r in rows]
            earlier = next((r["layout"] for r in rows if r["layout"]), None)
            kind = "the changed" if earlier else "a new"
            self._tell(workspace, "GhostAPI", f"Learning {kind} layout from {len(rows)} pages")
            needs = INVOICE_NEEDS if all("invoice" in p.text().lower() for p in pages) else ()
            printed_on = date.fromisoformat(rows[-1]["received"][:10])
            tell = partial(self._tell, workspace)
            lesson = learn(self.agent(workspace), pages, printed_on, needs, tell)
            weak = protection(lesson.reader, lesson.laws, pages, self._customers(workspace))
            added = self.store.add(
                "layout",
                workspace=workspace,
                program=program,
                document=lesson.reader.layout.document.lower(),
                created=now(),
                reader=lesson.reader.model_dump(mode="json"),
                laws=[x.model_dump() for x in lesson.laws],
                protection=[asdict(p) for p in weak],
                replaces=earlier,
                sources=numbers,
            )
            self._tell(workspace, "GhostAPI", f"Learned layout {added} and {len(lesson.laws)} checks it always obeys")
        except (CannotLearn, ModelError) as error:
            self._tell(workspace, "GhostAPI", f"Could not learn this layout yet. {error}")
        except Exception:
            log.exception("learning failed")
            self._tell(workspace, "GhostAPI", "Learning stopped because of an error. The pages are kept")
        else:
            # Pages that arrived in the meantime are looked at again too.
            for row in self.store.find("page", workspace=workspace, program=program):
                if row["id"] in numbers or unread(row):
                    self._safely(workspace, row["id"])
        # Learn again only if more pages are waiting than this round already had.
        left = [r for r in self.store.find("page", workspace=workspace, program=program) if unread(r)]
        self._tried[job] = sum(r["id"] in numbers for r in left)
        self._busy.discard(job)
        if left:
            self._learn_if_ready(workspace, program, page_of(left[-1]))

    def _strengthen(self, workspace: str, layout: dict[str, Any]) -> None:
        """Confirmed pages are new evidence: they show checks that the first few samples could not, or that a sum which
        was right to the cent so far is sometimes rounded."""
        rows = self.store.find("page", workspace=workspace, layout=layout["id"], status="filed")
        reader = reader_of(layout)
        readings = [r for r in (apply(reader, page_of(row)) for row in rows[-30:]) if r.explained]
        found, known = mine(readings), laws_of(layout)
        if set(found) != set(known) and {str(law) for law in known} <= {str(law) for law in found}:
            pages = [page_of(r) for r in rows[-10:]]
            weak = protection(reader, found, pages, self._customers(workspace))
            laws = [law.model_dump() for law in found]
            self.store.change("layout", {"id": layout["id"]}, laws=laws, protection=[asdict(p) for p in weak])
            self._tell(workspace, "GhostAPI", f"More pages gave more evidence: {len(found)} checks now")

    def _unguarded(self, workspace: str, layout: dict[str, Any]) -> list[str]:
        """Amounts on the pages of this layout that could still be changed without any check noticing."""
        rows = self.store.find("page", "id DESC", 10, workspace=workspace, layout=layout["id"])
        return unguarded(reader_of(layout), laws_of(layout), [page_of(r) for r in rows])

    # People

    def resolve(self, workspace: str, number: int, action: Action) -> None:
        """A person decides about a page that is held or proposed."""
        newly_trusted = False
        with self._locks[workspace], self.store.together():
            row = self._page(workspace, number)
            if row["status"] not in ("held", "proposed", "learning"):
                raise NotPossible(f"Page {number} is already {row['status']}")
            layout = self.store.one("layout", id=row["layout"]) if row["layout"] else None
            if action == "skip":
                self.store.change("page", {"id": number}, status="skipped", decided_by="person")
                self._tell(workspace, "person", "Decided not to file this page", number)
                if layout and row["status"] == "proposed":
                    self.store.change("layout", {"id": layout["id"]}, approved=0, trusted=0)
                    self._save_test(workspace, row, "stop", "A person rejected a page that had passed every check")
                return
            if layout is None or any(p["kind"] in STRANGE | {"ambiguous", "hidden text"} for p in row["problems"]):
                raise NotPossible("This page was not read completely, so there is no reliable record to file")
            new_customer = {p["kind"] for p in row["problems"]} == {"unknown customer"}
            self._welcome(workspace, row)
            self._file(workspace, number, layout, "person")
            if self._page(workspace, number)["status"] == "held":
                return
            # Everything else about a page of a new customer was right, so it says as much about the layout.
            if row["status"] == "proposed" or (new_customer and not layout["trusted"]):
                self._save_test(workspace, row, "go", "A person confirmed this page")
                approved = layout["approved"] + 1
                trusted = approved >= self.trust_after and (
                    approved >= PATIENCE_ENDS or not self._unguarded(workspace, layout)
                )
                self.store.change("layout", {"id": layout["id"]}, approved=approved, trusted=int(trusted))
                newly_trusted = trusted and not layout["trusted"]
                if newly_trusted:
                    self._tell(workspace, "GhostAPI", f"{approved} pages confirmed. This layout now files on its own")
            self._strengthen(workspace, {**layout, **(self.store.one("layout", id=layout["id"]) or {})})
        self._again(workspace, "unknown customer")
        if layout and newly_trusted:
            for other in self.store.find("page", workspace=workspace, layout=layout["id"], status="proposed"):
                self.process(workspace, other["id"])

    def settle_date(self, workspace: str, number: int, printed: str, meaning: date) -> None:
        """A person says which day an ambiguous date means. That settles it for every page of the layout."""
        with self._locks[workspace]:
            row = self._page(workspace, number)
            layout = self.store.one("layout", id=row["layout"]) if row["layout"] else None
            if not layout:
                raise NotPossible("This page has no layout yet")
            reader = reader_of(layout)
            left = [n for n in reader.notations.get("date", []) if means(n, printed) == meaning]
            if not left:
                raise NotPossible(f"'{printed}' cannot mean {meaning}")
            reader.notations["date"] = left
            self.store.change("layout", {"id": layout["id"]}, reader=reader.model_dump(mode="json"))
            self._tell(workspace, "person", f"Settled that {printed} means {meaning:%d %B %Y}", number)
            self._again(workspace, "ambiguous")

    # Rules

    def propose(self, workspace: str, number: int, action: Action) -> int:
        """Turn a decision about one remark into a rule, and try it on every page seen so far."""
        row = self._page(workspace, number)
        doubts = [p["words"] for p in row["problems"] if p["kind"].startswith("remark")]
        remark = next((where_and_what(c["name"], c["printed"]) for c in row["cells"] if c["words"] in doubts), None)
        layout = self.store.one("layout", id=row["layout"]) if row["layout"] else None
        if not remark or not layout:
            raise NotPossible("Only a page that was held for a remark can lead to a rule")
        model = self.agent(workspace)
        statement = propose_rule(model, layout["document"], remark, action)
        rule = self.store.add("rule", workspace=workspace, statement=statement, action=action, page=number)
        self.store.change("rule", {"id": rule}, trial=self._try(workspace, Rule(rule, statement, action), number))
        self._tell(workspace, "rule writer", f"Suggests: {statement}", number)
        return rule

    def _try(self, workspace: str, rule: Rule, origin: int) -> list[dict[str, Any]]:
        """What the rule would have changed. It contradicts a person if they decided such a page the other way."""
        judged = {r["text"]: r for r in self.store.find("remark", workspace=workspace)}
        remarks = [t for t, r in judged.items() if r["effect"] != "no effect"]
        model = self.agent(workspace)
        reader = RemarkReader(model, [*self._rules(workspace), rule])
        after = reader.judge("printed", remarks)
        self._trials[workspace, rule.id] = reader.known
        trial = []
        for row in self.store.find("page", workspace=workspace):
            for text in {where_and_what(c["name"], c["printed"]) for c in row["cells"]}:
                if text in after and after[text].rule == rule.id:
                    person = row["status"] if row["decided_by"] == "person" else ""
                    wanted = "filed" if rule.action == "file" else "skipped"
                    against = bool(person) and person != wanted
                    change = {
                        "page": row["id"],
                        "remark": text.partition(": ")[2],
                        "before": row["status"],
                        "after": wanted,
                    }
                    trial.append({**change, "origin": row["id"] == origin, "against_person": against})
        return trial

    def approve_rule(self, workspace: str, rule_id: int) -> None:
        with self._locks[workspace]:
            rule = self.store.one("rule", workspace=workspace, id=rule_id)
            if not rule or rule["active"]:
                raise NotPossible("There is no such rule waiting for approval")
            if any(t["against_person"] for t in rule["trial"]):
                raise NotPossible("This rule would undo a decision a person made. Decide those pages first or drop it")
            if not any(t["origin"] for t in rule["trial"]):
                raise NotPossible("This rule does not cover the page it came from, so it would not help")
            tried = Rule(rule_id, rule["statement"], rule["action"])
            remarks = RemarkReader(
                self.agent(workspace),
                [*self._rules(workspace), tried],
                self._trials.pop((workspace, rule_id), {}),  # judged with this rule when it was suggested
            )
            doubted = [r["text"] for r in self.store.find("remark", workspace=workspace) if r["effect"] != "no effect"]
            remarks.judge("printed", doubted)
            failed = self.run_tests(workspace, remarks)
            if failed:
                raise NotPossible(f"{failed} saved tests would fail with this rule")
            with self.store.together():
                self.store.change("rule", {"id": rule_id}, active=1)
                self._forget_trials(workspace)
                for effect in ("stops it", "unclear"):
                    self.store.remove("remark", workspace=workspace, effect=effect)
                self._remember(workspace, remarks)  # so that held pages need no agent when they are looked at again
                self._tell(workspace, "person", f"Approved the rule: {rule['statement']}")
            self._again(workspace, "remark")

    def drop_rule(self, workspace: str, rule_id: int) -> None:
        """Switch a rule off or refuse a suggestion. Remarks it decided are judged afresh next time."""
        with self._locks[workspace], self.store.together():
            self.store.remove("rule", workspace=workspace, id=rule_id)
            self.store.remove("remark", workspace=workspace, rule=rule_id)
            self._forget_trials(workspace)

    def _forget_trials(self, workspace: str) -> None:
        """Other suggestions were tried next to the old rules, so what was judged then may not be true any more."""
        for key in [k for k in self._trials if k[0] == workspace]:
            del self._trials[key]

    # Saved tests

    def _save_test(self, workspace: str, row: dict[str, Any], expected: str, why: str) -> None:
        self.store.add(
            "saved_test", workspace=workspace, page=row["id"], words=row["words"], expected=expected, why=why, passed=1
        )

    def run_tests(self, workspace: str, on_trial: RemarkReader | None = None) -> int:
        """Decide every saved page again. Returns how many no longer come out as a person said they should."""
        remarks, customers = on_trial or self._remarks(workspace), self._customers(workspace)
        layouts = [(reader_of(x), laws_of(x)) for x in self.store.find("layout", "id DESC", workspace=workspace)]
        cases, texts = [], defaultdict[str, list[str]](list)
        for test in self.store.find("saved_test", workspace=workspace):
            page = page_of(test)
            reader, laws = max(layouts, key=lambda x: likeness(x[0], page), default=(None, []))
            cases.append((test, page, reader, laws))
            if reader:
                texts[reader.layout.document] += free_texts(apply(reader, page), reader.familiar)
        for document, together in texts.items():  # one question about all remarks instead of one for each page
            remarks.judge(document, together)
        failed = 0
        for test, page, reader, laws in cases:
            go = reader is not None and decide(reader, laws, page, customers, remarks).go
            passed = go == (test["expected"] == "go")
            failed += not passed
            if on_trial is None:
                self.store.change("saved_test", {"id": test["id"]}, passed=int(passed))
        return failed

    # Helpers

    def _again(self, workspace: str, reason: str) -> None:
        """Look again at pages held for a reason that may be gone."""
        for row in self.store.find("page", workspace=workspace, status="held"):
            if any(p["kind"].startswith(reason) for p in row["problems"]):
                self.start(self._safely, workspace, row["id"])

    def _page(self, workspace: str, number: int) -> dict[str, Any]:
        row = self.store.one("page", workspace=workspace, id=number)
        if row is None:
            raise NotPossible(f"There is no page {number}")
        return row

    def agent(self, workspace: str) -> Metered:
        return Metered(self.model, self.store, workspace, self.allowance, self.day)

    def _welcome(self, workspace: str, row: dict[str, Any]) -> None:
        """A person who files a page of an unknown customer has checked the name, so it is known from now on."""
        name = next((c["printed"] for c in row["cells"] if c["name"] == "customer_name"), None)
        if name and name not in self._customers(workspace):
            self.store.add("customer", workspace=workspace, name=name)
            self._tell(workspace, "person", f"Confirmed the new customer {name}", row["id"])

    def _customers(self, workspace: str) -> set[str]:
        return {c["name"] for c in self.store.find("customer", workspace=workspace)}

    def _rules(self, workspace: str) -> list[Rule]:
        return [
            Rule(r["id"], r["statement"], r["action"]) for r in self.store.find("rule", workspace=workspace, active=1)
        ]

    def _remarks(self, workspace: str) -> RemarkReader:
        judged = self.store.find("remark", workspace=workspace)
        known = {r["text"]: Judged(r["effect"], r["reason"], r["rule"]) for r in judged}
        return RemarkReader(self.agent(workspace), self._rules(workspace), known)

    def _remember(self, workspace: str, remarks: RemarkReader) -> None:
        with self.store.together():
            for text, j in remarks.known.items():
                if not self.store.one("remark", workspace=workspace, text=text):
                    self.store.add(
                        "remark", workspace=workspace, text=text, effect=j.effect, reason=j.reason, rule=j.rule
                    )

    def _tell(self, workspace: str, who: str, what: str, page: int | None = None) -> None:
        self.store.add("event", workspace=workspace, at=now(), who=who, what=what, page=page)


def unread(row: dict[str, Any]) -> bool:
    """True if no layout explains this page, so that it can help to learn one."""
    return row["status"] == "learning" or (
        row["status"] == "held" and bool(STRANGE & {p["kind"] for p in row["problems"]})
    )


def page_of(row: dict[str, Any]) -> Page:
    stored = row["words"]
    return Page([Word(i, *w) for i, w in enumerate(stored["words"])], stored["width"], stored["height"])


def reader_of(layout: dict[str, Any]) -> Reader:
    return Reader.model_validate(layout["reader"])


def laws_of(layout: dict[str, Any]) -> list[Law]:
    return [Law(**x) for x in layout["laws"]]


def likeness(reader: Reader, page: Page) -> float:
    """1 if the layout explains the page, otherwise the share of its fixed text that is there."""
    reading = apply(reader, page)
    if reading.explained:
        return 1.0
    expected = max(1, len(reader.places))
    return min(0.99, len(reading.places) / expected) if reading.places else 0.0


def common(a: Page, b: Page) -> float:
    first, second = ({w.text for w in p.words if not any(c.isdigit() for c in w.text)} for p in (a, b))
    return len(first & second) / max(1, min(len(first), len(second)))


def key_of(record: dict[str, Any]) -> str:
    """What identifies a document: its number if it has one, otherwise all its values."""
    names = [n for n in record if n.endswith(("_number", "_no", "_id")) and isinstance(record[n], str)]
    first = next((n for n in ("invoice_number", *names) if record.get(n)), None)
    return record[first] if first else str(sorted((k, str(v)) for k, v in record.items() if k != "print_date"))


def without_print_date(record: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in record.items() if k != "print_date"}


def means(notation: Notation, printed: str) -> date | None:
    try:
        value = read("date", [notation], printed)
    except Unreadable:
        return None
    return value if isinstance(value, date) else None
