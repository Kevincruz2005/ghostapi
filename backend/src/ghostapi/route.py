"""The way through the screens of an old program, and how code follows it.

Agents find the way once, on a practice copy. From then on code types, and it never types blindly: before each key the
cursor has to be where it was in practice, and after each value the screen has to show exactly that value.
"""

import re
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel

from .terminal import Field, LineDropped, Screen, Terminal
from .values import candidates, show

ENTER, TAB, ESCAPE = "\r", "\t", "\x1b"
ECHO = 0.03  # seconds without a sign after which a program has shown what was typed
MESSAGES = 40  # a program can complain once for every record that it writes
Wanted = dict[str, Any]  # what someone wants entered: plain values, and `lines` with one dictionary for each line


class OffRoute(Exception):
    """The program shows something that it did not show in practice."""

    def __init__(self, message: str, screen: Screen):
        super().__init__(message)
        self.screen = screen


class DoesNotFit(Exception):
    """A value that cannot be typed into its field without changing it."""


class Step(BaseModel):
    """One field and what goes into it."""

    title: str
    label: str = ""  # empty if it is not the same every time
    row: int
    column: int
    width: int = 0
    shown: str = ""  # what a field had in it before, which tells how the program writes numbers and dates
    value: str = ""  # the name of a wanted value; empty if the same text is typed every time
    text: str = ""
    keep: bool = False  # leave what the program worked out by itself
    key: str = ENTER


class Place(BaseModel):
    row: int
    column: int
    width: int

    def on(self, screen: Screen) -> str:
        return screen.lines[self.row][self.column : self.column + self.width].strip()


class Route(BaseModel):
    before: list[Step]
    line: list[Step] = []  # once for each line
    after: list[Step]  # the last of these makes the entry final
    leaving: list[Step]
    line_height: int = 1
    most_lines: int = 0
    ends_below: bool = False  # the first step after the lines stands on the next free line


def typed(value: Any, field: Field) -> str:
    """The value in the form that the field shows, as wide as the field, so that nothing old is left behind it."""
    shown, width = field.shown, field.width
    text = str(value).strip()
    if re.fullmatch(r"0+(\.0+)?", shown):
        places = len(shown.partition(".")[2])
        try:
            number = Decimal(text)
        except InvalidOperation as error:
            raise DoesNotFit(f"'{text}' is not a number") from error
        result = f"{number:0{width}.{places}f}"
        if Decimal(result) != number or number < 0:
            raise DoesNotFit(f"'{text}' cannot be written like {shown}")
    elif notations := candidates("date", shown.strip()):
        try:
            result = show("date", notations[0], date.fromisoformat(text))
        except ValueError as error:
            raise DoesNotFit(f"'{text}' is not a date such as 2026-12-31") from error
    else:
        result = text.ljust(width) if width else text
    if (width and len(result) > width) or not result.isprintable():
        raise DoesNotFit(f"'{text}' does not fit into {width} characters")
    return result


def steps(route: Route, wanted: Wanted) -> Iterator[tuple[Step, Any]]:
    """Every step up to the final key, each with the value to type."""
    lines = wanted.get("lines", [])
    for step in route.before:
        yield step, wanted.get(step.value)
    for number, line in enumerate(lines):
        for step in route.line:
            yield step.model_copy(update={"row": step.row + number * route.line_height}), line.get(step.value)
    for number, step in enumerate(route.after):
        if number == 0 and route.ends_below:
            step = step.model_copy(update={"row": step.row + len(lines) * route.line_height})
        yield step, wanted.get(step.value)


def waits_at(step: Step, screen: Screen) -> bool:
    here = screen.cursor == (step.row, step.column) and screen.title == step.title
    return here and (not step.label or screen.label == step.label)


def take(terminal: Terminal, step: Step, value: Any = None) -> None:
    """Take one step, and stop at the first difference."""
    here = (step.row, step.column)
    screen = terminal.look(until=here)
    if terminal.closed:
        raise LineDropped("The program ended in the middle of the work")
    if not waits_at(step, screen):
        raise OffRoute("The program is not where it was in practice", screen)
    if not step.keep:
        text = typed(value, Field(step.row, step.column, step.width, step.shown)) if step.value else step.text
        terminal.send(text)
        if step.width and step.key:  # without a key the program goes on at once, and the next step will tell
            seen = _shows(terminal, step, text)
            if seen != text:
                raise OffRoute(f"The screen shows '{seen}' instead of '{text}'", terminal.screen())
    if step.key:
        terminal.send(step.key)


def _shows(terminal: Terminal, step: Step, text: str) -> str:
    """What stands in the field once the program has shown everything that was typed.

    Half a date in front of the end of an older one can look right for a moment. So the text has to stay, and longer if
    the cursor has not come to the end of it, as in a field that is shorter than it looks.
    """
    seen, before, same = "", None, 0
    for _ in range(20):
        screen = terminal.look(quiet=ECHO)
        seen = screen.lines[step.row][step.column : step.column + len(text)]
        same = same + 1 if screen == before else 0
        at_end = len(text) > 1 and screen.column >= step.column + len(text) - 1
        if terminal.closed or (seen == text and same >= (1 if at_end else 4)):
            break
        before = screen
    return seen


def follow(
    terminal: Terminal, route: Route, wanted: Wanted, final: Callable[[Screen], None] = lambda screen: None
) -> None:
    """Type everything. `final` is called with the last screen before the key that makes the entry final."""
    if len(wanted.get("lines", [])) > route.most_lines:
        raise DoesNotFit(f"More than {route.most_lines} lines were never practised")
    todo = list(steps(route, wanted))
    for number, (step, value) in enumerate(todo, 1):
        if number == len(todo):
            final(terminal.look(until=(step.row, step.column)))
        take(terminal, step, value)


def settle(terminal: Terminal, route: Route) -> None:
    """Wait for the screen after the final key. A program can stop at messages first, until someone presses Enter."""
    first, before = route.leaving[0], None
    for _ in range(MESSAGES):
        screen = terminal.look(until=(first.row, first.column))
        if waits_at(first, screen) or terminal.closed or screen == before:
            return
        terminal.send(ENTER)
        before = screen


def on_the_way_out(terminal: Terminal, route: Route) -> int | None:
    """The step of leaving at which the program waits already, if it has gone there by itself."""
    screen = terminal.look()
    return next((n for n, step in enumerate(route.leaving) if waits_at(step, screen)), None)


def leave(terminal: Terminal, route: Route, start: int = 0) -> None:
    """Go out through the menus. Some programs only save their files on the way out."""
    for step in route.leaving[start:]:
        take(terminal, step)
    terminal.look(until=(-1, -1))
    if not terminal.closed:
        raise OffRoute("The program did not end", terminal.screen())
