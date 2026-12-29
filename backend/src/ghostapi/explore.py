"""Agents find the way through an old program by using a practice copy of it, as a new clerk would.

An agent only says what the program is asking for. Where the field is, how wide it is, how a number is written there,
which steps repeat for every line and which key makes the entry final is all worked out by code from what happened.
"""

import logging
import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, create_model
from pydantic import Field as Setting

from .llm import Asks
from .route import ENTER, ESCAPE, TAB, DoesNotFit, OffRoute, Route, Step, Wanted, take
from .terminal import LineDropped, Screen, Terminal
from .values import candidates, read

log = logging.getLogger(__name__)

MOST_MOVES = 120
TRIES = 3
PAPER = 1.5  # seconds that a page may take to come out
STUCK = 4  # moves without any effect
FIXED, KEEP, KEY = "a fixed text", "leave as shown", "only a key"
KEYS = {"enter": ENTER, "tab": TAB, "escape": ESCAPE, "none": ""}

ANSWER = """Answer with:
asks: what the program asks for in the field where it waits, in a few words.
fill: the name of the value that belongs there. Or "{fixed}" for anything else you have to type, such as a menu
  choice, a code from the advice, or Y; write it in `text`. Or "{keep}" if the program filled it in by itself and
  nobody gave you a value for it. Or "{key}" to press a key without typing, for example at an empty field that ends a
  list or when the program waits for any key.
key: the key to press afterwards. Usually enter. Use none if the program takes the choice at once, as many menus do.

A question with a choice such as (Y/N) always gets its letter as "{fixed}", even if the program shows one already."""

ENTERING = """You are a new clerk. You learn to {goal} with an old text program, on a practice copy where nothing can go
wrong, until its printer gives out the page. You see the screen and are told at which field it waits, and say what goes
there. One field at a time.

{answer}

Use each value once, exactly where it belongs. "{keep}" is wrong while a value for that field is still to enter. Only
when a program starts and asks for today's date, leave the date it shows.
If the program refuses something, read its message and correct it.

Advice from the people who work with it: {advice}"""

LEAVING = """You have finished your work in an old text program and leave it now, through its own menus, until it
ends. You see the screen and are told at which field it waits, and say what goes there. One step at a time.

In a menu choose the entry that returns, goes back, quits or exits. Never start new work. If you are in a form, leave it
with an empty field or with escape.

{answer}"""

LIST_DONE = f"All lines of the list are entered. If this is the start of another line, end the list with '{KEY}'."


TASKS = (
    "Nothing is printed yet.",
    "Everything is entered. Now confirm it with Y and get it printed. If it asks for another one, say N.",
    "Your work is done. Leave the program.",
)


class CannotFind(Exception):
    """The agent did not get through the program."""


class Move(BaseModel):
    asks: str = Setting(json_schema_extra={"maxLength": 120})
    fill: str
    text: str = Setting(json_schema_extra={"maxLength": 80})
    key: Literal["enter", "tab", "escape", "none"]


class Tried(BaseModel):
    step: Step
    line: int | None = None  # which line of the document it belongs to


Tell = Callable[[Screen, str], None]
Place = tuple[str, str, int, int]
Where = tuple[int | None, str]  # the line, if it is on one, and the name of a value


def names(wanted: Wanted) -> dict[str, Where]:
    """Every wanted value under a name that an agent can point to."""
    found: dict[str, Where] = {k: (None, k) for k in wanted if k != "lines"}
    for number, line in enumerate(wanted.get("lines", [])):
        found |= {f"line {number + 1} {k}": (number, k) for k in line}
    return found


def value_of(wanted: Wanted, line: int | None, name: str) -> object:
    return wanted[name] if line is None else wanted["lines"][line][name]


def find_way(model: Asks, connect: Callable[[], Terminal], goal: str, advice: str, wanted: Wanted,
             printed: Callable[[float], bool], tell: Tell = lambda screen, what: None) -> Route:  # fmt: skip
    """Try until the agent gets through, and tell it each time what went wrong before."""
    lessons: list[str] = []
    for _ in range(TRIES):
        with connect() as terminal:
            try:
                return explore(model, terminal, goal, " ".join([advice, *lessons]), wanted, printed, tell)
            except (CannotFind, LineDropped) as error:
                lessons.append(f"In an earlier try this went wrong: {error}.")
                log.info("trying again: %s", error)
    raise CannotFind(lessons[-1])


def explore(model: Asks, terminal: Terminal, goal: str, advice: str, wanted: Wanted,
            printed: Callable[[float], bool], tell: Tell = lambda screen, what: None) -> Route:  # fmt: skip
    """Let an agent enter one document, and make a route of what it did."""
    known = names(wanted)
    fills = Setting(json_schema_extra={"enum": [FIXED, KEEP, KEY, *known]})
    shape = create_model("Move", __base__=Move, fill=(str, fills))
    answer = ANSWER.format(fixed=FIXED, keep=KEEP, key=KEY)
    entering = ENTERING.format(goal=goal, advice=advice or "none", keep=KEEP, answer=answer)
    lines = len(wanted.get("lines", []))
    parts: tuple[list[Tried], ...] = ([], [], [])  # what was done in each part of the work, see TASKS
    empty: dict[Place, str] = {}  # what each field showed before anybody typed there
    questioned: set[Place] = set()
    part, idle, note = 0, 0, ""
    for _ in range(MOST_MOVES):
        screen = terminal.look()
        if terminal.closed:
            break
        entered = {(t.line, t.step.value) for t in straight(parts[0])}
        missing = {n: where for n, where in known.items() if where not in entered}
        if part == 0 and not missing:
            part = 1
        if missing and len(parts[0]) >= len(known) and printed(0):
            raise CannotFind(f"The page was printed, but these values were never entered: {', '.join(missing)}")
        if part == 1 and parts[1] and printed(PAPER):
            part = 2
        path = straight(parts[part])
        if part == 0 and (more := _next_line(path, screen, lines)):
            for step, line in more:  # the other lines are typed like the first one
                tell(terminal.look(), f"line {line + 1}: {_told(step)}")
                take(terminal, step, value_of(wanted, line, step.value) if step.value else None)
                parts[part].append(Tried(step=step, line=line if step.value else None))
            continue
        # In a list, what stands before the field is the value before it and no label.
        typed_so_far = [str(value_of(wanted, t.line, t.step.value)) for t in path if t.step.value]
        label = "" if any(text in screen.label for text in typed_so_far) else screen.label
        list_done = lines and not label and not any(line is not None for line, _ in missing.values())
        values = [f"{n} = {value_of(wanted, *where)}" for n, where in missing.items()]
        ask = "\n".join([
            screen.text(), "", TASKS[part], f"Still to enter: {', '.join(values) or 'nothing'}",
            f"Your last steps: {' | '.join(_done(t.step) for t in path[-8:]) or 'none'}",
            note, _waits(screen, label), LIST_DONE if list_done else "",
        ])  # fmt: skip
        system = LEAVING.format(answer=answer) if part == 2 else entering
        move = model.ask(shape, [{"role": "system", "content": system}, {"role": "user", "content": ask}], "low")
        step, line = _step(screen, label, move, known, list(missing.values()), wanted)
        step.shown = empty.setdefault(place(step), step.shown)
        if (doubt := _doubt(step, missing, wanted, started=bool(parts[0]))) and place(step) not in questioned:
            questioned.add(place(step))
            note = doubt
            continue
        tell(screen, f"{move.asks}: {_told(step)}")
        try:
            _try(terminal, step, value_of(wanted, line, step.value) if step.value else None)
        except (DoesNotFit, OffRoute) as error:
            note = f"That cannot be typed there: {error}"
            continue
        after = terminal.look()
        note, idle = ("Nothing changed after your last step", idle + 1) if after == screen else ("", 0)
        if idle >= STUCK or sum(place(t.step) == place(step) for t in parts[part]) >= STUCK:
            raise CannotFind(f"The agent got stuck at '{screen.title}'")
        parts[part].append(Tried(step=step, line=line))
    if part < 2 or not terminal.closed:
        raise CannotFind("The agent did not get to a printed page and out again")
    first, rest, leaving = (straight(p) for p in parts)
    return build([*first, *rest], leaving, lines)


def _try(terminal: Terminal, step: Step, value: object) -> None:
    """Type, and see whether the program went on by itself, as menus do. Then the key would hit the next screen."""
    before = terminal.screen()
    take(terminal, step.model_copy(update={"key": ""}), value)
    now = terminal.look()
    inside = now.row == before.row and before.column <= now.column <= before.column + step.width
    if not terminal.closed and (step.keep or not step.key or (now.title == before.title and inside)):
        terminal.send(step.key)
    else:
        step.key = ""


def _waits(screen: Screen, label: str) -> str:
    """The question itself. On a full screen agents easily answer another one than the one the cursor is at."""
    field = screen.field()
    if not field:
        return f"The program waits for a key, behind the text '{label}'. What do you do?"
    where = f"behind the text '{label}'" if label else f"in the column '{screen.heading}' of the list"
    shows = f"It shows '{field.shown}'" if field.shown.strip() else "It is empty"
    return (
        f"The program waits at the field {where}. {shows} and has room for {field.width} characters. What goes there?"
    )


def _done(step: Step) -> str:
    """One step as the agent is reminded of it."""
    key = next(name for name, key in KEYS.items() if key == step.key)
    return f"{step.label or 'field'}: {step.value or (KEEP if step.keep else repr(step.text.strip()))}, {key}"


def _told(step: Step) -> str:
    """What is typed, for people who watch."""
    if step.value:
        return f"the {step.value.replace('_', ' ')}"
    if step.keep:
        return "left as it is"
    return f"'{step.text.strip()}'" if step.text.strip() else "only a key"


def _doubt(step: Step, missing: dict[str, Where], wanted: Wanted, started: bool) -> str:
    """Slips that agents make again and again. Each is worth one question back."""
    shown = step.shown.strip()
    if step.keep and started and candidates("date", shown):
        dates = [n for n, where in missing.items() if candidates("date", str(value_of(wanted, *where)))]
        return f"This is a field for a date, and {dates[0]} is still to enter. It belongs here." if dates else ""
    if step.text and step.width > 2 and re.search("[1-9]", shown):
        return f"The program worked out '{shown}' here by itself. Leave it as shown, unless the advice says otherwise."
    return ""


def _next_line(path: list[Tried], screen: Screen, lines: int) -> list[tuple[Step, int]]:
    """The steps for the next line, once the first one is done and the cursor stands below its beginning."""
    begun = [i for i, t in enumerate(path) if t.line is not None]
    if not begun:
        return []
    first = path[begun[0] :]
    top = first[0].step
    number = max(t.line for t in first if t.line is not None) + 1
    if number >= lines or screen.column != top.column or screen.row <= first[-1].step.row or screen.title != top.title:
        return []
    size = next((i for i, t in enumerate(first) if t.line not in (0, None)), len(first))
    down = (screen.row - top.row) // number
    return [(t.step.model_copy(update={"row": t.step.row + number * down}), number) for t in first[:size]]


def _is(value: object, text: str) -> bool:
    """Whether a text that the agent wrote out is this value, however it wrote it."""
    try:
        return Decimal(text) == Decimal(str(value))
    except InvalidOperation:
        days = [read("date", candidates("date", t)[:1], t) for t in (text, str(value)) if candidates("date", t)]
        return text == str(value) or (len(days) == 2 and days[0] == days[1])


def _step(screen: Screen, label: str, move: Move, known: dict[str, Where], missing: list[Where],
          wanted: Wanted) -> tuple[Step, int | None]:  # fmt: skip
    field = screen.field()
    step = Step(title=screen.title, label=label, row=screen.row, column=screen.column, key=KEYS[move.key])
    if field:
        step.width, step.shown = field.width, field.shown
    line, name = known.get(move.fill, (None, ""))
    step.value = name
    if move.fill == KEEP:
        step.keep = True
    elif move.fill == FIXED:
        text = move.text.strip("`'\" ")
        if (len(text) > 1 or not label) and (
            same := [where for where in missing if _is(value_of(wanted, *where), text)]
        ):
            line, step.value = same[0]  # the agent wrote out a value instead of naming it
            return step, line
        step.text = text.ljust(step.width)[: step.width or None] if step.key == ENTER else text
    elif move.fill == KEY:
        step.key = step.key or ENTER
        step.text = " " * step.width if step.key == ENTER else ""
    return step, line


def build(done: list[Tried], leaving: list[Tried], lines: int) -> Route:
    """Make a route of the steps that led somewhere. Raises if the lines of the document were not entered alike."""
    starts = [next((i for i, t in enumerate(done) if t.line == n), -1) for n in range(lines)]
    if not lines:
        return Route(before=[t.step for t in done[:-1]], after=[done[-1].step], leaving=[t.step for t in leaving])
    if -1 in starts or starts != sorted(starts) or lines < 2:
        raise CannotFind("The lines were not entered one after the other")
    size = starts[1] - starts[0]
    groups = [[t.step for t in done[start : start + size]] for start in starts]
    height = groups[1][0].row - groups[0][0].row
    alike = [[(s.row - n * height, s.column, s.value, s.text, s.key) for s in g] for n, g in enumerate(groups)]
    if any(group != alike[0] for group in alike) or any(b - a != size for a, b in pairwise(starts)):
        raise CannotFind("The lines were not entered in the same way")
    after = [t.step for t in done[starts[-1] + size :]]
    below = bool(after) and (after[0].row, after[0].column) == (groups[-1][0].row + height, groups[0][0].column)
    if below:
        after[0] = after[0].model_copy(update={"row": groups[0][0].row})
    return Route(
        before=[t.step for t in done[: starts[0]]], line=groups[0], after=after, leaving=[t.step for t in leaving],
        line_height=height, most_lines=lines, ends_below=below,
    )  # fmt: skip


def place(step: Step) -> Place:
    return step.title, step.label, step.row, step.column


def straight(tried: list[Tried]) -> list[Tried]:
    """Without the detours: whoever comes back to a field did not need what they did since the first time."""
    path: list[Tried] = []
    for t in tried:
        seen = [i for i, p in enumerate(path) if place(p.step) == place(t.step)]
        if seen:
            del path[seen[0] :]
        path.append(t)
    return path
