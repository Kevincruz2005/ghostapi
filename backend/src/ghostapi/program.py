"""The old program that GhostAPI may use at a terminal, with its practice copy and its printer.

One terminal server can serve many companies. Then the first line that is sent names the company, and each print job
says at its top for which company it is, as printer drivers do.
"""

import hashlib
import logging
import queue
import re
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from pydantic import BaseModel

from .capture import BadJob, page_from_job
from .enter import Refused, Typist
from .explore import CannotFind
from .learn import CannotLearn
from .llm import ModelError
from .page import Page
from .practice import Way, practise
from .route import DoesNotFit, OffRoute, Wanted
from .service import PRINTER_DESK, Service
from .store import now
from .terminal import LineDropped, Screen, Terminal

log = logging.getLogger(__name__)

AT_ONCE = 6  # terminals in use side by side
JOB_NAME = re.compile(rb'\A\s*\x1b%-12345X@PJL JOB NAME="([\w-]{1,80})"\r?\n')
PRACTICE = "practice"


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
        self.typist = Typist(service.store, self._terminal, self._file, self._tell)
        self._workers = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="typist")
        self._practice: defaultdict[str, queue.Queue[bytes]] = defaultdict(queue.Queue)
        self._learning: set[str] = set()
        self._given: set[int] = set()  # requests that a worker has been given
        self._asking = threading.Lock()
        self._lines: dict[str, Terminal] = {}

    # The program and its printer

    def _company(self, workspace: str) -> str:
        """The token of a workspace is a secret, so its company has another name."""
        return hashlib.sha256(workspace.encode()).hexdigest()[:24] if self.shared else ""

    def _terminal(self, workspace: str, watch: Any) -> Terminal:
        self._lines[workspace] = Terminal(self.address, watch, self._company(workspace))
        return self._lines[workspace]

    def printed(self, job: bytes) -> None:
        """A job from the printer port belongs to the company it names, and otherwise to the desk of the printer."""
        named = JOB_NAME.match(job)
        name = named[1].decode() if named else ""
        if name.startswith(PRACTICE):
            return self._practice[name.removeprefix(PRACTICE)].put(job[named.end() :] if named else job)
        desks = self.service.store.find("workspace") if name else []
        workspace = next((d["id"] for d in desks if self._company(d["id"]) == name), None if name else PRINTER_DESK)
        if workspace is None:
            log.warning("a print job names a company that nobody uses")
            return
        job = job[named.end() :] if named else job
        if not self.typist.takes_paper(workspace, job):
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

    def enter(self, workspace: str, key: str, wanted: Wanted) -> dict[str, Any]:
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

    def cut(self, workspace: str) -> bool:
        """Drop the line in the middle of the work, to see what happens then."""
        terminal = self._lines.get(workspace)
        if terminal is None or terminal.closed:
            return False
        terminal.hang_up()
        return True

    # Learning

    def learn(self, workspace: str) -> None:
        """Practise on a copy of the program, in the background."""
        if self.task is None:
            raise Refused("Nobody has said yet what should be entered into this program")
        if workspace in self._learning:
            raise Refused("It is practising already")
        self._learning.add(workspace)
        self._workers.submit(self._learn, workspace, self.task)

    def learning(self, workspace: str) -> bool:
        return workspace in self._learning

    def _learn(self, workspace: str, task: Task) -> None:
        company = self._company(workspace)

        def paper(seconds: float) -> Page | None:
            try:
                return page_from_job(self._practice[company].get(timeout=max(seconds, 0.01)))
            except (queue.Empty, BadJob):
                return None

        def tell(screen: Screen, what: str) -> None:
            self.typist.saw(workspace, 0, screen)
            self._tell(workspace, what)

        try:
            way = practise(self.service.agent(workspace), lambda: Terminal(self.address, greeting=PRACTICE + company),
                           paper, task.document, task.advice, task.again, task.examples, tell)  # fmt: skip
            self.keep(workspace, way)
            self._tell(workspace, f"Learned how to enter one {task.document}. A person has to approve it")
        except (CannotFind, CannotLearn, ModelError, LineDropped, OffRoute, DoesNotFit, OSError) as error:
            self._tell(workspace, f"Could not learn it. {error}")
        except Exception:
            log.exception("practising failed")
            self._tell(workspace, "Practising stopped because of an error")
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
