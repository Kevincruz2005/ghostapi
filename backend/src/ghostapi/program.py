"""The old program that GhostAPI may use at a terminal, with its practice copy and its printer.

The terminal server is told on the first line whose books to open: `books`, `practice` for a copy of them, or, if every
workspace has a company of its own, that company. A print job says at its top from whose books it comes, as printer
drivers do.
"""

import hashlib
import logging
import queue
import re
import threading
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from pydantic import BaseModel

from .capture import BadJob, page_from_job
from .enter import FROM_PAGE, Refused, Typist
from .explore import CannotFind
from .learn import CannotLearn
from .llm import ModelError
from .page import Page
from .practice import Paper, Way, practise, rehearse
from .route import DoesNotFit, OffRoute, Wanted
from .service import PRINTER_DESK, Service
from .store import now
from .terminal import LineDropped, Screen, Terminal

log = logging.getLogger(__name__)

AT_ONCE = 6  # terminals in use side by side
JOB_NAME = re.compile(rb'\A\s*\x1b%-12345X@PJL JOB NAME="([\w-]{1,80})"\r?\n')
BOOKS, PRACTICE = "books", "practice"
Fault = Literal["none", "typing", "saving", "printer"]  # when the line drops, or that a page is lost


class Task(BaseModel):
    """What people tell GhostAPI about something it should learn to enter."""

    document: str
    advice: str
    again: str  # how a document can be printed once more
    examples: list[Wanted]


class Program:
    def __init__(self, service: Service, name: str, address: tuple[str, int], task: Task | None = None,
                 shared: bool = False, demo: bool = False):  # fmt: skip
        """`shared` is a terminal server with one company for each workspace. A `demo` was learned before."""
        self.service, self.name, self.address, self.task, self.shared = service, name, address, task, shared
        self.demo = demo
        self.alone = True  # at this printer
        self.typist = Typist(service.store, self._terminal, self._file, self._tell)
        self._workers = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="typist")
        self._practice: defaultdict[str, queue.Queue[bytes]] = defaultdict(queue.Queue)
        self._learning: set[str] = set()
        self._given: set[int] = set()  # requests that a worker has been given
        self._asking = threading.Lock()
        self._lines: dict[str, Terminal] = {}
        self._faults: dict[str, Fault] = {}
        self.finished: Callable[[str], None] = lambda workspace: None
        self.typist.after_final = lambda workspace: self._cut(workspace, "saving")

    # The program and its printer

    def _company(self, workspace: str) -> str:
        """The token of a workspace is a secret, so its company has another name."""
        return hashlib.sha256(workspace.encode()).hexdigest()[:24] if self.shared else BOOKS

    def serves(self, workspace: str) -> bool:
        """Anybody can open a desk, but only the desk of the printer may use the real program."""
        return self.shared or workspace == PRINTER_DESK

    def _terminal(self, workspace: str, watch: Any) -> Terminal:
        def seen(screen: Screen) -> None:
            watch(screen)
            row = self.service.store.one("request", workspace=workspace, state="typing")
            if row and str(next(iter(row["wanted"]["lines"][0].values()))) in screen.text():
                self._cut(workspace, "typing")

        armed = self._faults.get(workspace) == "typing"
        self._lines[workspace] = Terminal(self.address, seen if armed else watch, self._company(workspace))
        return self._lines[workspace]

    def printed(self, job: bytes) -> None:
        """A job from the printer port belongs to the company it names, and otherwise to the desk of the printer."""
        named = JOB_NAME.match(job)
        name = named[1].decode() if named else ""
        if name.startswith(PRACTICE):
            return self._practice[name.removeprefix(PRACTICE)].put(job[named.end() :] if named else job)
        workspace = PRINTER_DESK if name in ("", BOOKS) else None
        if self.shared and name:
            desks = [d["id"] for d in self.service.store.find("workspace")]
            workspace = next((desk for desk in desks if self._company(desk) == name), None)
        if workspace is None:
            log.warning("a print job names a company that nobody uses")
            return
        job = job[named.end() :] if named else job
        if self._faults.get(workspace) == "printer":
            self._faults[workspace] = "none"
            return
        ours = name or self.alone  # a page without a name can be from another program at the same printer
        if not (ours and self.typist.takes_paper(workspace, job)):
            self.service.receive(workspace, self.name if name else "printer", job)

    def _file(self, workspace: str, program: str, job: bytes) -> int:
        return self.service.receive(workspace, program, job)[0]

    def _tell(self, workspace: str, what: str) -> None:
        self.service.store.add("event", workspace=workspace, at=now(), who="typist", what=what)

    # Entering

    def resume(self) -> None:
        for workspace, number in self.typist.resume():
            self._given.add(number)
            self._workers.submit(self._work, workspace, number)

    def enter(self, workspace: str, key: str, wanted: Wanted, page: bool = False) -> dict[str, Any]:
        """`page` says that this comes from a printed page. Nobody else may use the keys that stand for one."""
        if key.startswith(FROM_PAGE) and not page:
            raise Refused(f"A key cannot begin with {FROM_PAGE}")
        with self._asking:  # two calls with one key are one request
            row = self.typist.ask(workspace, self.name, key, wanted)
            if row["id"] not in self._given:
                self._given.add(row["id"])
                self._workers.submit(self._work, workspace, row["id"])
        return row

    def look_again(self, workspace: str, number: int) -> None:
        """A person has seen to the program or the printer, and wants to know now."""
        row = self.service.store.one("request", workspace=workspace, id=number)
        if not row or row["state"] != "person":
            raise Refused("This request does not wait for a person")
        state = "doubt" if row["number"] else "saved"
        self.service.store.change("request", {"id": number}, state=state, tries=0, looks=0, changed=now())
        self._workers.submit(self._work, workspace, number)

    def _work(self, workspace: str, number: int) -> None:
        try:
            self.typist.work(workspace, number)
        except Exception:
            log.exception("request %s stopped", number)
        self.finished(workspace)

    # What can go wrong, on request

    def arm(self, workspace: str, fault: Fault) -> None:
        self._faults[workspace] = fault

    def _cut(self, workspace: str, fault: Fault) -> None:
        """Drop the line now if that was asked for. It happens once."""
        if self._faults.get(workspace) == fault:
            self._faults[workspace] = "none"
            self._lines[workspace].hang_up()

    # Learning

    def learn(self, workspace: str) -> None:
        """Practise on a copy of the program, in the background."""
        if self.task is None:
            raise Refused("Nobody has said yet what should be entered into this program")
        if workspace in self._learning:
            raise Refused("It is practising already")
        self._learning.add(workspace)
        self.typist.screens[workspace].clear()
        self._workers.submit(self._learn, workspace, self.task)

    def learning(self, workspace: str) -> bool:
        return workspace in self._learning

    def rehearse(self, workspace: str, wanted: Wanted) -> dict[str, Any]:
        """Enter something on the practice copy, and return what its printout says."""
        if workspace in self._learning:
            raise Refused("It is practising already")
        copy = self._practice_copy(self._company(workspace))
        return rehearse(*copy, self.typist.way(workspace, self.name), wanted)

    def _practice_copy(self, company: str) -> tuple[Callable[[], Terminal], Paper]:
        """Its terminal and its printer."""

        def paper(seconds: float) -> Page | None:
            try:
                return page_from_job(self._practice[company].get(timeout=max(seconds, 0.01)))
            except (queue.Empty, BadJob):
                return None

        return lambda: Terminal(self.address, greeting=PRACTICE + company), paper

    def _learn(self, workspace: str, task: Task) -> None:
        company = self._company(workspace)

        def tell(screen: Screen, what: str) -> None:
            self.typist.saw(workspace, 0, screen)
            say(what)

        def say(what: str) -> None:
            self._tell(workspace, what)
            self.typist.saw(workspace, 0, what)

        try:
            agent, copy = self.service.agent(workspace), self._practice_copy(company)
            way = practise(agent, *copy, task.document, task.advice, task.again, task.examples, tell)
            self.keep(workspace, way)
            say(f"Learned how to enter one {task.document}. A person has to approve it")
        except (CannotFind, CannotLearn, ModelError, LineDropped, OffRoute, DoesNotFit, OSError) as error:
            say(f"Could not learn it. {error}")
        except Exception:
            log.exception("practising failed")
            say("Practising stopped because of an error")
        finally:
            self._learning.discard(workspace)

    def keep(self, workspace: str, way: Way, approved: bool = False) -> None:
        """Keep what was learned. Its layout is trusted, because what stood on the practice pages was known."""
        store, learned = self.service.store, way.model_dump(mode="json")
        with store.together():
            store.remove("way", workspace=workspace, program=self.name)
            store.add("way", workspace=workspace, program=self.name, document=way.document, learned=learned,
                      created=now(), approved=int(approved))  # fmt: skip
            confirmed = len(self.task.examples) if self.task else 0
            store.add("layout", workspace=workspace, program=self.name, document=way.document, created=now(),
                      reader=learned["reader"], laws=learned["laws"], approved=confirmed, trusted=1)  # fmt: skip

    def approve(self, workspace: str) -> None:
        if not self.service.store.one("way", workspace=workspace, program=self.name):
            raise Refused("There is nothing to approve yet")
        self.service.store.change("way", {"workspace": workspace, "program": self.name}, approved=1)
