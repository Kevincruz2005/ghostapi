"""Learn a whole task on a practice copy of an old program: how to enter a document, look it up again and prove it.

One agent finds the way with the first example. Then code types the others, and their printouts teach GhostAPI the
layout and which printed value belongs to which typed one. Nobody has to confirm these pages, because what should be on
them is known.
"""

import logging
import re
from collections import Counter
from collections.abc import Callable
from datetime import date
from typing import Any, Self

from pydantic import BaseModel, model_validator

from .explore import CannotFind, Tell, find_way
from .laws import Law
from .learn import CannotLearn, Lesson, learn
from .llm import Asks
from .page import Page
from .proof import Links, differences, link
from .reader import Reader, apply
from .route import DoesNotFit, OffRoute, Place, Route, Step, Wanted, follow, leave, settle
from .store import Store
from .terminal import LineDropped, Screen, Terminal
from .values import candidates

log = logging.getLogger(__name__)

NUMBER = "number"  # the only thing that is asked for when a document is looked up
TRIES = 3
PAPER = 5.0  # seconds that a page may take to come out

Paper = Callable[[float], Page | None]  # waits so long for the next page from the printer


class Way(BaseModel):
    """All that was learned about one kind of document in one program."""

    document: str
    example: Wanted  # shows which values there are and how they are written
    enter: Route
    look_up: Route  # prints a document again, from its number
    number: Place  # where the screen shows the number of a new document before the final key
    links: Links
    reader: Reader
    laws: list[Law]

    @model_validator(mode="after")
    def _only_looks(self) -> Self:
        """Looking something up happens after a crash, so it may never come to the place where an entry is saved."""
        saves = _place(self.enter.after[-1])
        if any(_place(s) == saves for s in [*self.look_up.before, *self.look_up.after, *self.look_up.leaving]):
            raise ValueError("The way to look something up goes through the key that saves an entry")
        return self

    def always_typed(self) -> dict[str, str]:
        """What is typed the same way every time, so a person approves it once for all entries."""
        kept = [s for s in [*self.enter.before, *self.enter.line, *self.enter.after] if s.text.strip() and s.width]
        places: Counter[str] = Counter()
        named: dict[str, str] = {}
        for step in kept:
            name = step.label or f"in every line, column {step.column + 1}"
            places[name] += 1
            named[f"{name} ({places[name]})" if places[name] > 1 else name] = step.text.strip()
        return named


def well_named(way: Way) -> Way:
    """An amount that is printed without a label was typed under some name, which says what it is."""
    text = way.model_dump_json()
    for name, places in way.links.page.items():
        if (
            len(places) == 1
            and re.fullmatch(r"\w+_below_\d+", places[0])
            and f'"{name}"' not in way.reader.model_dump_json()
        ):
            text = text.replace(f'"{places[0]}"', f'"{name}"')
    return Way.model_validate_json(text)


def _place(step: Step) -> tuple[str, str, int, int]:
    return step.title, step.label, step.row, step.column


def approved_ways(store: Store, workspace: str) -> list[Way]:
    return [Way.model_validate(row["learned"]) for row in store.find("way", workspace=workspace, approved=1)]


def practise(model: Asks, connect: Callable[[], Terminal], paper: Paper, document: str, advice: str,
             again: str, examples: list[Wanted], tell: Tell = lambda screen, what: None) -> Way:  # fmt: skip
    """Learn from examples that the practice copy accepts. They should differ in every value and in their length.

    `advice` is what a colleague would say about entering a document, and `again` about printing it once more.
    """
    first, *others = sorted(examples, key=lambda w: abs(len(w.get("lines", [])) - 2))  # two lines show what repeats
    pages: list[Page] = []

    def printed(seconds: float) -> bool:
        page = paper(seconds)
        pages.extend([page] if page else [])
        return page is not None

    def repeat(way: Route) -> list[Screen]:
        """Enter the other examples the same way, now without the agent."""
        finals: list[Screen] = []
        for wanted in others:
            with connect() as terminal:
                follow(terminal, way, wanted, finals.append)
                if not printed(PAPER):
                    raise CannotFind("The program printed nothing for one of the examples")
                leave(terminal, way)
        return finals

    tries = 0
    while True:
        tries += 1
        enter = find_way(model, connect, f"enter one {document}", advice, first, printed, tell)
        enter.most_lines = max(len(w.get("lines", [])) for w in examples)
        del pages[:-1]
        try:
            screens = repeat(enter)
            break
        except (CannotFind, OffRoute, DoesNotFit, LineDropped) as error:
            if tries == TRIES:
                raise
            log.info("learning the way again: %s", error)
            advice += " In an earlier try the same steps did not work for the next example. Enter only what is wanted."
    done = [first, *others]
    lesson, links = _layout(model, document, done, pages)
    readings = [apply(lesson.reader, page) for page in pages]
    numbers = [str(r.record()[f"{document}_number"]) for r in readings]
    number = _shown(screens, numbers[1:])

    def printed_again(seconds: float) -> bool:
        page = paper(seconds)
        wrong = differences(done[-1], apply(lesson.reader, page), links, lesson.laws) if page else []
        if wrong:
            raise CannotFind(f"The page that came out is not {document} {numbers[-1]}")
        return page is not None

    goal = f"print one {document} again that was entered before, from its number. Never enter a new one"
    look_up = find_way(model, connect, goal, again, {NUMBER: numbers[-1]}, printed_again, tell)
    way = Way(
        document=document, example=first, enter=enter, look_up=look_up, number=number, links=links,
        reader=lesson.reader, laws=lesson.laws,
    )  # fmt: skip
    return well_named(way)


def rehearse(connect: Callable[[], Terminal], paper: Paper, way: Way, wanted: Wanted) -> dict[str, Any]:
    """Enter something on the practice copy the way that was learned, and return what the page says."""
    with connect() as terminal:
        follow(terminal, way.enter, wanted)
        settle(terminal, way.enter)
        page = paper(PAPER)
        leave(terminal, way.enter)
    if page is None:
        raise CannotFind("The program printed nothing on the practice copy")
    reading = apply(way.reader, page)
    if wrong := differences(wanted, reading, way.links, way.laws):
        raise CannotFind(f"On the practice copy {wrong[0]}")
    return reading.record()


def _layout(model: Asks, document: str, done: list[Wanted], pages: list[Page]) -> tuple[Lesson, Links]:
    """What is printed is known here, so a layout that misses some of it is not taken."""
    dated = any(candidates("date", str(value)) for name, value in done[0].items() if name != "lines")
    needs = (f"{document}_number", *([f"{document}_date"] if dated else []))
    faults: list[str] = []
    for _ in range(TRIES):
        lesson = learn(model, pages, printed_on=date.today(), needs=needs)
        readings = [apply(lesson.reader, page) for page in pages]
        links = link(list(zip(done, readings, strict=True)))
        wrong = [d for w, r in zip(done, readings, strict=True) for d in differences(w, r, links, lesson.laws)]
        faults = wrong or [f"{name} is typed but not printed" for name in links.unproven(done[0])]
        if not faults:
            return lesson, links
    raise CannotLearn(faults)


def _shown(screens: list[Screen], numbers: list[str]) -> Place:
    """The place on the last screen that had the number of the document each time, with or without zeros before it."""
    found: set[tuple[int, int, int]] | None = None
    for screen, number in zip(screens, numbers, strict=True):
        spots = {
            (row, match.start(), len(match[0]))
            for row, line in enumerate(screen.lines)
            for match in re.finditer(r"\w+", line) if match[0].lstrip("0") == number.lstrip("0")
        }  # fmt: skip
        found = spots if found is None else found & spots
    if not found:
        raise CannotFind("The program does not show the number of a new document before it is final")
    row, column, width = min(found)
    return Place(row=row, column=column, width=width)
