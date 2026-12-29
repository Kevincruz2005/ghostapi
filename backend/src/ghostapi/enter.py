"""Enter what someone asked for into an old program, exactly once, whatever breaks on the way.

saved -> typing -> final -> done       the printout shows everything, and the program was left through its menus
           |          |
           |          +--> doubt       it is not known whether the program has kept it: print it again and compare
           +--> saved                  nothing was final yet, so it can be typed again
                          person       a page with this reference shows something else, or nothing helps

The state is on disk before the final key is pressed. After a crash of either side the program itself is asked what it
has, and nothing is typed a second time unless it does not have it.
"""

import logging
import queue
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any

from .capture import BadJob, page_from_job
from .practice import NUMBER, Way
from .proof import about, differences
from .reader import Reading, apply
from .route import DoesNotFit, OffRoute, Wanted, follow, leave, on_the_way_out, settle
from .store import Store, now
from .terminal import LineDropped, Screen, Terminal

log = logging.getLogger(__name__)

REFERENCE = "reference"  # the value that GhostAPI makes itself, so that an entry can be recognised among all others
FROM_PAGE = "printed/"  # the key of a request that comes from a page, followed by the number of its entry
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without the ones that are easily mixed up
TRIES = 3  # times that one request is typed, or looked up in vain
MOST_WAITING = 20  # requests of one workspace that are not finished
PAPER = 8.0  # seconds that a page may take to come out
PAUSE = 0.5  # seconds before another try
SCREEN = ". The screen says: "
OPEN = ("saved", "typing", "final", "doubt")

Connect = Callable[[str, Callable[[Screen], None]], Terminal]  # a terminal for this workspace
Tell = Callable[[str, str], None]


class Refused(Exception):
    """A request that cannot be entered as it is."""


class Full(Refused):
    """Too much is waiting. The same request can be entered later."""


class Typist:
    """Works through the requests of each workspace one after the other, as one clerk at one terminal would."""

    def __init__(self, store: Store, connect: Connect, file: Callable[[str, str, bytes], int],
                 tell: Tell = lambda workspace, what: None, paper: float = PAPER):  # fmt: skip
        self.store, self.connect, self.file, self.tell, self.patience = store, connect, file, tell, paper
        self.screens: defaultdict[str, deque[tuple[int, int, Screen | str]]] = defaultdict(lambda: deque(maxlen=400))
        self._paper: defaultdict[str, queue.Queue[bytes]] = defaultdict(queue.Queue)
        self._busy: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
        self._at_work: set[str] = set()
        self.compare: Callable[[dict[str, Any], Reading], list[str]] = lambda request, reading: []  # with another paper
        self.after_final: Callable[[str], None] = lambda workspace: None  # the demo pulls the plug here

    def ask(self, workspace: str, program: str, key: str, wanted: Wanted) -> dict[str, Any]:
        """Take a request. The same key is the same request, however often it is sent."""
        way = self.way(workspace, program)
        if earlier := self.store.one("request", workspace=workspace, program=program, key=key):
            if {k: v for k, v in earlier["wanted"].items() if k != REFERENCE} != wanted:
                raise Refused("This key was used before for something else")
            return earlier
        expected = {*way.links.page} - {REFERENCE, "lines"} | ({"lines"} if way.enter.line else set())
        if set(wanted) != expected:
            raise Refused(f"Send exactly these values: {', '.join(sorted(expected))}")
        for line in wanted.get("lines", []):
            if set(line) != set(way.links.line):
                raise Refused(f"Every line needs exactly these values: {', '.join(sorted(way.links.line))}")
        if sum(self.store.count("request", workspace=workspace, state=s) for s in OPEN) >= MOST_WAITING:
            raise Full("Too many requests are waiting already")
        wanted = wanted | {REFERENCE: "G" + "".join(secrets.choice(LETTERS) for _ in range(9))}
        number = self.store.add("request", workspace=workspace, program=program, key=key, wanted=wanted, state="saved",
                                created=now(), changed=now())  # fmt: skip
        return self._row(number)

    def way(self, workspace: str, program: str) -> Way:
        row = self.store.one("way", workspace=workspace, program=program)
        if not row or not row["approved"]:
            raise Refused("Nobody has approved yet how to enter something into this program")
        return Way.model_validate(row["learned"])

    def takes_paper(self, workspace: str, job: bytes) -> bool:
        """What the program prints while it is being used belongs to the entry that is under way."""
        if workspace not in self._at_work:
            return False
        self._paper[workspace].put(job)
        return True

    def resume(self) -> list[tuple[str, int]]:
        """After a start: whatever was going on has stopped, so put it into a state from which it is safe to go on."""
        for row in self.store.find("request", "id", state="typing"):
            self._change(row["id"], "saved", "GhostAPI stopped before the final key")
        for row in self.store.find("request", "id", state="final"):
            self._change(row["id"], "doubt", "GhostAPI stopped after the final key")
        return [(r["workspace"], r["id"]) for s in ("saved", "doubt") for r in self.store.find("request", state=s)]

    def work(self, workspace: str, number: int) -> dict[str, Any]:
        """Bring one request to an end."""
        with self._busy[workspace]:
            self._at_work.add(workspace)
            try:
                while (row := self._row(number))["state"] in ("saved", "doubt"):
                    way = self.way(workspace, row["program"])
                    if row["state"] == "doubt":
                        self._look_up(row, way)
                    else:
                        self._type(row, way)
            finally:
                self._at_work.discard(workspace)
        return row

    def _type(self, row: dict[str, Any], way: Way) -> None:
        number, wanted = row["id"], row["wanted"]
        if row["tries"] >= TRIES:
            return self._change(number, "person", f"Typed {TRIES} times in vain. {row['message']}")
        self._change(number, "typing", tries=row["tries"] + 1)

        def final(screen: Screen) -> None:
            self._change(number, "final", number=way.number.on(screen))

        try:
            with self._terminal(row) as terminal:
                follow(terminal, way.enter, wanted, final)
                self.after_final(row["workspace"])
                settle(terminal, way.enter)
                job, reading = self._printed(row, way)
                leave(terminal, way.enter)
        except DoesNotFit as error:
            return self._change(number, "person", f"This cannot be typed into the program: {error}")
        except (OffRoute, LineDropped, OSError) as error:
            message = f"{error}{_said(error)}"
            if self._row(number)["state"] == "final":
                return self._change(number, "doubt", message)
            time.sleep(PAUSE)
            return self._change(number, "saved", f"{message}. The last key was not pressed, so nothing was entered")
        self._judge(row, way, job, reading, "The printer gave nothing out")

    def _look_up(self, row: dict[str, Any], way: Way) -> None:
        """Ask the program itself. Its number was on the screen before the final key."""
        number = row["id"]
        if row["looks"] >= TRIES:
            return self._change(number, "person", f"Looked it up {TRIES} times in vain. {row['message']}")
        self._change(number, "doubt", looks=row["looks"] + 1)
        self._say(row["workspace"], number, f"Not sure whether {row['number']} was saved, so the program is asked")
        try:
            with self._terminal(row) as terminal:
                start = 0
                try:
                    follow(terminal, way.look_up, {NUMBER: row["number"]})
                    settle(terminal, way.look_up)
                except OffRoute:  # what a crash kept from being printed can come out at once, without a question
                    if (already := on_the_way_out(terminal, way.look_up)) is None:
                        raise
                    start = already
                job, reading = self._printed(row, way)
                leave(terminal, way.look_up, start)
        except (OffRoute, LineDropped, DoesNotFit, OSError) as error:
            time.sleep(PAUSE)
            return self._change(number, "doubt", f"{error}{_said(error)}")
        if reading and not about(row["wanted"], reading, way.links, REFERENCE):
            return self._change(number, "saved", f"The program has not kept it: {row['number']} is something else")
        self._judge(row, way, job, reading, "The printer gave nothing out")

    def _judge(self, row: dict[str, Any], way: Way, job: bytes, reading: Reading | None, nothing: str) -> None:
        number, wanted = row["id"], row["wanted"]
        if reading is None:
            return self._change(number, "doubt", nothing)
        if not about(wanted, reading, way.links, REFERENCE):
            return self._change(number, "doubt", "The page that came out belongs to something else")
        if wrong := differences(wanted, reading, way.links, way.laws) + self.compare(row, reading):
            return self._change(number, "person", f"The printout is not what was asked for: {'; '.join(wrong[:3])}")
        if unproven := way.links.unproven(wanted):
            return self._change(
                number, "person", f"Entered, but never printed and so not proven: {', '.join(unproven)}"
            )
        page = self.file(row["workspace"], row["program"], job)
        self._change(number, "done", "The printout shows everything that was asked for", page=page)

    def _say(self, workspace: str, number: int, what: str) -> None:
        self.tell(workspace, what)
        self.saw(workspace, number, what)

    def _terminal(self, row: dict[str, Any]) -> Terminal:
        workspace = row["workspace"]
        while not self._paper[workspace].empty():
            self._paper[workspace].get()  # left over from before
        return self.connect(workspace, lambda screen: self.saw(workspace, row["id"], screen))

    def saw(self, workspace: str, number: int, screen: Screen | str) -> None:
        """Keep a screen, or a word about what happens between two screens."""
        seen = self.screens[workspace]
        if not seen or seen[-1][1:] != (number, screen):
            seen.append((seen[-1][0] + 1 if seen else 1, number, screen))

    def _printed(self, row: dict[str, Any], way: Way) -> tuple[bytes, Reading | None]:
        try:
            job = self._paper[row["workspace"]].get(timeout=self.patience)
            return job, apply(way.reader, page_from_job(job))
        except (queue.Empty, BadJob):
            return b"", None

    def _row(self, number: int) -> dict[str, Any]:
        row = self.store.one("request", id=number)
        assert row
        return row

    def _change(self, request: int, state: str, message: str | None = None, **values: Any) -> None:
        if message is not None:
            values["message"] = message
            self._say(self._row(request)["workspace"], request, message.partition(SCREEN)[0])
        self.store.change("request", {"id": request}, state=state, changed=now(), **values)


def _said(error: Exception) -> str:
    """What the program shows instead, for the person who has to look."""
    lines = [" ".join(x.split()) for x in error.screen.lines if x.strip()] if isinstance(error, OffRoute) else []
    return f"{SCREEN}{' / '.join(lines[-4:])}" if lines else ""


def shown_request(row: dict[str, Any]) -> dict[str, Any]:
    """A request as those see it who made it."""
    return {
        "request": row["id"], "key": row["key"], "state": row["state"], "done": row["state"] == "done",
        "waits_for_a_person": row["state"] == "person", "number": row["number"], "message": row["message"],
        "reference": row["wanted"][REFERENCE], "page": row["page"],
    }  # fmt: skip
