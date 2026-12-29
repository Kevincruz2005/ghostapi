"""A page reader: a description of one printed layout that both reads a page and prints it back.

An agent writes the description. This module runs it. Nothing an agent writes is ever executed as code.

Reading claims words. Fixed wording, labels and table headings claim the words that never change, fields and
table columns claim the values. A page is explained only if every word was claimed exactly once and the typed
values print back to exactly the words on the page.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from functools import partial

from pydantic import BaseModel

from .page import PHRASE_GAP, SAME_LINE, Page, Word, disguised, join, phrases
from .values import (
    NUMERIC,
    Ambiguous,
    Kind,
    Notation,
    Unreadable,
    Value,
    candidates,
    loose,
    prints,
    read,
)

SLACK = 3.0  # points a word may stick out of its learned column
DRIFT = 10.0  # points a label may stand beside its learned place, because a wide table pushes the rest of a page
YEARS_APART = 5  # a sample date further than this from the day of printing was read wrongly
PLAIN = 3  # different values that show what kind a field really is
LONGEST_BLANK = 4  # characters of a mark for "no value", such as n/a
NUMBER = re.compile(r"\W?\d[\d,.]*\.\d\d")  # an amount, not a house number
TABLE = "table"


class Area(BaseModel):
    """A part of the page: between two fixed texts, and between two x positions."""

    x0: float
    x1: float
    after: str | None = None  # fixed text whose line starts the area; None is the page top
    before: str | None = None  # fixed text whose line ends it, not included; None is the page bottom
    drop: float | None = None  # only the line this many points below `after`, for programs that fill in printed forms


class PrintedField(BaseModel):
    """A value outside the table, found by the label on its left or by its area."""

    name: str
    kind: Kind
    label: str | None = None
    column: str | None = None  # the table column the value stands under
    prefix: str = ""  # fixed characters glued to the front of the value, such as #
    area: Area | None = None
    first_line: int = 1  # which of the area's lines belong to this field
    last_line: int | None = None
    free_text: bool = False  # a person can type anything here, such as remarks
    optional: bool = False


class Column(BaseModel):
    name: str
    kind: Kind
    heading: str
    free_text: bool = False
    optional: bool = False
    place: tuple[float, float] | None = None  # where the heading stands, if no column ever moves


class Table(BaseModel):
    columns: list[Column]
    row_start: str  # a column that has a value on the first line of every row
    in_order: bool = False  # headings do not stand over their values, so a row without gaps is read left to right


class Layout(BaseModel):
    """Everything that is fixed about one kind of printed page."""

    document: str
    fields: list[PrintedField]
    table: Table | None = None
    wording: list[str] = []  # other text that is the same on every page
    inner: list[str] = []  # fixed text that follows a value within one phrase, as in "due 3 May without discount"

    @classmethod
    def empty(cls) -> "Layout":
        return cls(document="", fields=[])


class Reader(BaseModel):
    """A layout plus what code measured on the sample pages."""

    layout: Layout
    notations: dict[str, list[Notation]] = {}
    blanks: dict[str, list[str]] = {}
    places: dict[str, tuple[float, float]] = {}
    filled: list[str] = []  # columns that had a value in every row
    familiar: dict[str, list[str]] = {}  # table texts and shapes of codes that more than one sample page printed


@dataclass
class Problem:
    kind: str
    message: str
    words: list[int] = field(default_factory=list)


@dataclass
class Cell:
    """One value on the page: what was printed, what it means, and which words it came from."""

    name: str
    kind: Kind
    printed: str
    words: list[int]
    row: int | None = None
    prefix: str = ""
    value: Value = None
    free_text: bool = False


@dataclass
class Reading:
    cells: list[Cell] = field(default_factory=list)
    fixed: list[int] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    places: dict[str, float] = field(default_factory=dict)

    @property
    def explained(self) -> bool:
        return not self.problems

    def record(self) -> dict[str, Value | list[dict[str, Value]]]:
        values: dict[str, Value | list[dict[str, Value]]] = {c.name: c.value for c in self.cells if c.row is None}
        rows: dict[int, dict[str, Value]] = {}
        for cell in self.cells:
            if cell.row is not None:
                rows.setdefault(cell.row, {})[cell.name] = cell.value
        if rows:
            values["lines"] = [rows[i] for i in sorted(rows)]
        return values


def find(page: Page, text: str, taken: set[int], *, inner: bool = False) -> list[tuple[int, list[Word]]]:
    """Places where fixed text stands on its own, not as the tail of a longer phrase. It may wrap to the next line.

    `inner` text is the opposite: it only counts behind a value.
    """
    wanted = text.split()
    hits = []
    for index, line in enumerate(page.lines if wanted else []):
        for i, first in enumerate(line):
            if first.text != wanted[0] or first.id in taken:
                continue
            if inner != bool(i and _touch(line[i - 1], first, taken)):
                continue
            if inner and not any(c.isdigit() for c in line[i - 1].text):
                continue
            words = _match(line[i:], wanted, taken)
            for below in page.lines[index + 1 : index + 3]:
                if len(words) == len(wanted):
                    break
                start = next((k for k, w in enumerate(below) if abs(w.x0 - first.x0) <= SLACK), None)
                more = [] if start is None else _match(below[start:], wanted[len(words) :], taken)
                if not more:
                    break
                words += more
            if len(words) == len(wanted):
                hits.append((index, words))
    return hits


def _match(line: list[Word], wanted: list[str], taken: set[int]) -> list[Word]:
    words: list[Word] = []
    for word, text in zip(line, wanted, strict=False):
        if word.text != text or word.id in taken:
            break
        words.append(word)
    return words


def _touch(left: Word, right: Word, taken: set[int]) -> bool:
    return left.id not in taken and right.x0 - left.x1 <= PHRASE_GAP * right.size


def present(columns: list[Column], headings: list[str]) -> list[Column] | None:
    """The columns behind these headings, if they are the known ones in order and only optional ones are missing."""
    found = []
    for column in columns:
        if len(found) < len(headings) and column.heading == headings[len(found)]:
            found.append(column)
        elif not column.optional:
            return None
    return found if found and len(found) == len(headings) else None


def stacks(words: list[Word]) -> list[list[Word]]:
    """Group heading words that stand above, below or right next to each other, left to right."""
    groups: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w.x0):
        last = groups[-1] if groups else None
        if last and word.x0 - max(w.x1 for w in last) <= PHRASE_GAP * word.size:
            last.append(word)
        else:
            groups.append([word])
    return [sorted(g, key=lambda w: (round(w.y / SAME_LINE), w.x0)) for g in groups]


class _Run:
    """One pass of a layout over a page."""

    def __init__(self, layout: Layout, page: Page):
        self.layout, self.page = layout, page
        self.out = Reading()
        self.taken: set[int] = set()
        self.anchors: dict[str, int] = {}
        self.by_place: set[int] = set()  # words taken by unlabelled fields; their lines still count
        self.table_lines: tuple[int, int] | None = None
        self.columns: dict[str, tuple[float, float]] = {}

    def claim(self, words: list[Word]) -> None:
        self.taken.update(w.id for w in words)

    def fix(self, text: str, line: int, words: list[Word]) -> None:
        self.claim(words)
        self.out.fixed += [w.id for w in words]
        self.anchors.setdefault(text, line)
        self.out.places.setdefault(text, words[0].x0)

    def problem(self, kind: str, message: str, words: list[Word] | None = None) -> None:
        self.out.problems.append(Problem(kind, message, [w.id for w in words or []]))

    def frame(self) -> None:
        """Claim what never changes, then the values that are found through it."""
        hidden = [w for w in self.page.words if w.hidden]
        if hidden:
            self.problem("hidden text", f"Text a person cannot see: '{join(hidden)}'", hidden)
        for word in disguised(self.page.words):
            message = (
                f"'{word.text}' is not what it looks like: some letters are from another alphabet or printed backwards"
            )
            self.problem("hidden text", message, [word])
            self.claim(hidden)
        self.headings()
        labels = {f.label: f.optional for f in self.layout.fields if f.label}
        wording = {text: False for text in [*self.layout.wording, *self.layout.inner] if text not in labels}
        texts = sorted((labels | wording).items(), key=lambda item: -len(item[0].split()))
        # A text can stand right behind another fixed text, so what is not found at first is looked for once more.
        for text, _ in [*texts, *texts]:
            if text in self.anchors:
                continue
            hits = find(self.page, text, self.taken, inner=text in self.layout.inner)
            if hits:
                self.fix(text, *hits[0])
        for text, optional in texts:
            if text not in self.anchors and not optional:
                self.problem("missing wording", f"'{text}' is not on this page")
        for item in self.layout.fields:
            if item.label and item.label in self.anchors:
                self.labelled(item)
        self.rows()

    def run(self) -> Reading:
        self.frame()
        for item in self.layout.fields:
            if not item.label:
                self.placed(item)
        left = [w for w in self.page.words if w.id not in self.taken]
        for line in Page(left, 0, 0).lines if left else []:
            beside = [w for full in self.page.lines if line[0] in full for w in full if w.x1 <= line[0].x0]
            where = f", printed to the right of '{join(phrases(beside)[-1])}'" if beside else ""
            self.problem("unexplained", f"Nothing explains '{join(line)}'{where}", line)
        return self.out

    def headings(self) -> None:
        """Find the table by its headings. Columns move with their content, so they are located on every page."""
        table = self.layout.table
        if not table:
            return
        for start, height in ((i, h) for i in range(len(self.page.lines)) for h in (1, 2, 3)):
            groups = stacks([w for line in self.page.lines[start : start + height] for w in line])
            columns = present(table.columns, [" ".join(w.text for w in g) for g in groups])
            if columns:
                words = [w for g in groups for w in g]
                self.claim(words)
                self.out.fixed += [w.id for w in words]
                self.table_lines = (start, start + height)
                self.columns = {
                    c.name: (min(w.x0 for w in g), max(w.x1 for w in g)) for c, g in zip(columns, groups, strict=True)
                }
                # A program can leave out a heading and print values under it all the same.
                if all(c.place and abs(c.place[0] - self.columns[c.name][0]) <= SLACK for c in columns):
                    self.columns |= {c.name: c.place for c in table.columns if c.place and c.name not in self.columns}
                return
        self.problem("missing wording", f"The table headings '{' | '.join(c.heading for c in table.columns)}' "
                                        "are not on this page")  # fmt: skip

    def column_of(self, words: list[Word]) -> str:
        """The column whose heading shares a left edge, right edge or centre with these words."""
        x0, x1 = words[0].x0, words[-1].x1
        misses = {n: min(abs(x0 - a), abs(x1 - b), abs(x0 + x1 - a - b) / 2) for n, (a, b) in self.columns.items()}
        return min(misses, key=misses.__getitem__)

    def cell(self, name: str, kind: Kind, words: list[Word], *, row: int | None = None, prefix: str = "",
             free_text: bool = False) -> None:  # fmt: skip
        printed = join(words)
        self.claim(words)
        if prefix and not printed.startswith(prefix):
            self.problem("wrong form", f"{name}: '{printed}' does not start with '{prefix}'", words)
        self.out.cells.append(
            Cell(name, kind, printed.removeprefix(prefix), [w.id for w in words], row, prefix, free_text=free_text)
        )

    def labelled(self, item: PrintedField) -> None:
        assert item.label
        index = self.anchors[item.label]
        line = self.page.lines[index]
        if all(w.id in self.taken for w in line) and index + 1 < len(self.page.lines) and self.wraps(item.label, index):
            line = self.page.lines[index + 1]
        words: list[Word] = []
        started = False
        for word in line:
            if word.x0 < self.out.places[item.label]:
                continue
            if word.id in self.taken:
                if started and words:
                    break
                started = True
                continue
            if item.area and not (item.area.x0 - SLACK <= word.x0 and word.x1 <= item.area.x1 + SLACK):
                continue
            words.append(word)
        if item.column and self.columns:
            groups = phrases(words)
            alone = len(groups) == 1 and sum(f.label == item.label for f in self.layout.fields) == 1
            words = [w for group in groups if alone or self.column_of(group) == item.column for w in group]
        elif any(f.label == item.label and f.column for f in self.layout.fields):
            words = phrases(words)[0] if words else []  # the other values on this line have their own columns
        if words:
            self.cell(item.name, item.kind, words, prefix=item.prefix, free_text=item.free_text)
        elif not item.optional:
            self.problem("missing value", f"Nothing is printed next to '{item.label}'")

    def wraps(self, label: str, index: int) -> bool:
        return (
            " ".join(w.text for w in self.page.lines[index]) != label
            and label.split()[0] == self.page.lines[index][0].text
        )

    def bounds(self, area: Area) -> tuple[int, int] | None:
        start = 0 if area.after is None else self.line_of(area.after)
        end = len(self.page.lines) if area.before is None else self.line_of(area.before)
        if start is None or end is None:
            return None
        if area.drop is None:
            return start, end
        height = self.page.lines[start][0].y + area.drop
        return next(((i, i + 1) for i, x in enumerate(self.page.lines) if abs(x[0].y - height) <= SAME_LINE), None)

    def line_of(self, text: str) -> int | None:
        if text == TABLE:
            return self.table_lines[0] if self.table_lines else None
        return self.anchors.get(text)

    def placed(self, item: PrintedField) -> None:
        if not item.area:
            self.problem("bad layout", f"{item.name} has neither a label nor an area")
            return
        limits = self.bounds(item.area)
        found: list[list[Word]] = []
        if limits:
            for line in self.page.lines[limits[0] : limits[1]]:
                inside = [w for w in line if item.area.x0 - SLACK <= w.x0 and w.x1 <= item.area.x1 + SLACK]
                if item.column and self.columns:
                    inside = [w for group in phrases(inside) if self.column_of(group) == item.column for w in group]
                if any(w.id not in self.taken or w.id in self.by_place for w in inside):
                    found.append([w for w in inside if w.id not in self.taken])
        chosen = found[item.first_line - 1 : item.last_line]
        words = [w for line in chosen for w in line]
        if words:
            self.by_place.update(w.id for w in words)
            self.cell(item.name, item.kind, words, prefix=item.prefix, free_text=item.free_text)
        elif not item.optional:
            self.problem("missing value", f"{item.name} is not where it should be")

    def rows(self) -> None:
        table = self.layout.table
        if not table or not self.table_lines:
            return
        start = self.table_lines[1]
        end = min((line for line in self.anchors.values() if line >= start), default=len(self.page.lines))
        rows: list[dict[str, list[Word]]] = []
        for line in self.page.lines[start:end]:
            cells: dict[str, list[Word]] = {}
            groups = phrases([w for w in line if w.id not in self.taken])
            if table.in_order and len(groups) == len(self.columns) == len(table.columns):
                rows.append({c.name: group for c, group in zip(table.columns, groups, strict=True)})
                continue
            for group in groups:
                # Two columns of numbers can be only one space apart.
                apart = all(NUMBER.search(w.text) for w in group) and len({self.column_of([w]) for w in group}) > 1
                for part in [[w] for w in group] if apart else [group]:
                    cells.setdefault(self.column_of(part), []).extend(part)
            if table.row_start in cells or not rows:
                rows.append(cells)
            else:
                for name, words in cells.items():
                    rows[-1].setdefault(name, []).extend(words)
        for number, cells in enumerate(rows):
            for column in table.columns:
                if column.name in cells:
                    self.cell(column.name, column.kind, cells[column.name], row=number, free_text=column.free_text)


def lay(layout: Layout, page: Page) -> Reading:
    """Claim every word on the page, without interpreting the values yet."""
    return _Run(layout, page).run()


def key(cell: Cell) -> str:
    return cell.name if cell.row is None else f"lines.{cell.name}"


def apply(reader: Reader, page: Page) -> Reading:
    """Read a page. A value only counts if printing it back gives the same characters."""
    out = lay(reader.layout, page)
    for text, x in out.places.items():
        low, high = reader.places.get(text, (x, x))
        if not low - DRIFT <= x <= high + DRIFT:
            out.problems.append(Problem("moved", f"'{text}' has moved on the page"))
    for row in _rows(out):
        missing = [name for name in reader.filled if name not in row]
        if missing:
            words = [w for cell in row.values() for w in cell.words]
            out.problems.append(Problem("incomplete row", f"A table row has no {', '.join(missing)}", words))
    for cell in out.cells:
        if cell.printed in reader.blanks.get(notation_key(cell), []):
            continue
        try:
            cell.value = read(cell.kind, reader.notations.get(notation_key(cell), []), cell.printed)
        except Ambiguous as error:
            out.problems.append(Problem("ambiguous", f"{cell.name}: {error}", cell.words))
        except Unreadable as error:
            out.problems.append(Problem("wrong form", f"{cell.name}: {error}", cell.words))
    return out


def notation_key(cell: Cell) -> str:
    """Dates share one notation per layout: a program does not mix them on one page."""
    return "date" if cell.kind == "date" else key(cell)


def refine(reader: Reader, reading: Reading) -> bool:
    """Drop notations that a new page rules out: one 25/04/26 settles what 03/04/26 meant. True if anything changed."""
    changed = False
    for cell in reading.cells:
        name = notation_key(cell)
        possible = reader.notations.get(name, [])
        left = [n for n in possible if prints(cell.kind, n, cell.printed)]
        if left and len(left) < len(possible):
            reader.notations[name] = left
            changed = True
    return changed


def _is_recent(notation: Notation, text: str, printed_on: date) -> bool:
    """20/11/26 is not a day in 2020 if the program printed it in 2026."""
    day = read("date", [notation], text)
    return isinstance(day, date) and abs((day - printed_on).days) <= YEARS_APART * 366


def fit(layout: Layout, pages: list[Page], printed_on: date | None = None) -> tuple[Reader, list[str]]:
    """Measure notations and positions on sample pages. Returns the reader and what is wrong with the layout."""
    faults: list[str] = []
    printed: dict[str, tuple[Kind, set[str]]] = {}
    places: dict[str, tuple[float, float]] = {}
    readings = [lay(layout, page) for page in pages]
    for number, reading in enumerate(readings, 1):
        faults += [f"Page {number}: {p.kind}: {p.message}" for p in reading.problems]
        for text, x in reading.places.items():
            low, high = places.get(text, (x, x))
            places[text] = (min(low, x), max(high, x))
        for cell in reading.cells:
            if cell.kind == "text" and (number_text := _stray_number(cell, pages[number - 1])):
                faults.append(f"Page {number}: {cell.name} also takes in {number_text}, which is a value of its own")
            printed.setdefault(notation_key(cell), (cell.kind, set()))[1].add(cell.printed)
    notations, blanks = {}, {}
    for name, (kind, texts) in printed.items():
        if kind in ("text", "code") and len(texts) >= PLAIN:
            for better, looks in (("money", NUMBER.fullmatch), ("date", partial(candidates, "date"))):
                if all(looks(t) for t in texts):
                    faults.append(
                        f"{name} prints only values such as {min(texts)}, so its kind is {better}, not {kind}"
                    )
        if kind == "text":
            continue
        if kind == "code":
            faults += [f"{name}: '{t}' has spaces, so it is not a code" for t in sorted(texts) if " " in t][:2]
            continue
        empty = sorted(t for t in texts if not any(c.isdigit() for c in t))
        if len(empty) > 2 or any(len(t) > LONGEST_BLANK for t in empty):
            faults.append(f"{name} is not a {kind}: it prints {', '.join(empty[:4])}")
        blanks[name] = empty
        filled = sorted(texts - set(empty))
        fitting = [n for n in candidates(kind, filled[0]) if all(prints(kind, n, t) for t in filled)] if filled else []
        if kind == "date":
            fitting = [n for n in fitting if all(_is_recent(n, t, printed_on or date.today()) for t in filled)]
        fitting = fitting or loose(kind, filled)
        if filled and not fitting:
            faults.append(f"{name}: no single {kind} notation prints all of {', '.join(filled[:4])}")
        notations[name] = fitting
    filled, gaps = always_filled(layout, readings)
    faults += gaps
    return Reader(
        layout=layout, notations=notations, blanks=blanks, places=places, filled=filled, familiar=_familiar(readings)
    ), faults


def shape_of(text: str) -> str:
    """INV-4200 and INV-4201 are the same code with other digits. Texts of several words stay as they are."""
    return text if " " in text else re.sub(r"\d+", "#", text)


def _familiar(readings: list[Reading]) -> dict[str, list[str]]:
    """Words a table keeps using, such as Material or T, and codes like INV-4200 come from the program, not a person."""
    pages: dict[tuple[str, str], int] = {}
    for reading in readings:
        texts = [(c, shape_of(c.printed)) for c in reading.cells if c.kind in ("text", "code")]
        for name, text in {
            (c.name, shape) for c, shape in texts if c.row is not None or (shape != c.printed and not c.free_text)
        }:
            pages[name, text] = pages.get((name, text), 0) + 1
    result: dict[str, list[str]] = {}
    for (name, text), count in sorted(pages.items()):
        if count > 1:
            result.setdefault(name, []).append(text)
    return result


def _rows(reading: Reading) -> list[dict[str, Cell]]:
    rows: dict[int, dict[str, Cell]] = {}
    for cell in reading.cells:
        if cell.row is not None:
            rows.setdefault(cell.row, {})[cell.name] = cell
    return [rows[i] for i in sorted(rows)]


def _stray_number(cell: Cell, page: Page) -> str:
    """A number that stands apart from the other words of a text belongs to something else on the page."""
    words = [w for w in page.words if w.id in cell.words]
    groups = [join(g) for line in Page(words, 0, 0).lines for g in phrases(line)] if words else []
    numbers = [g for g in groups if NUMBER.fullmatch(g)]
    return numbers[0] if numbers and len(groups) > 1 else ""


def always_filled(layout: Layout, readings: list[Reading]) -> tuple[list[str], list[str]]:
    """Columns with a value in every row, and rows that are probably something else, such as a subtotal."""
    rows = [row for reading in readings for row in _rows(reading)]
    filled, faults = [], []
    columns = layout.table.columns if layout.table and rows else []
    for column in columns:
        present = [row for row in rows if column.name in row]
        if len(present) == len(rows):
            filled.append(column.name)
        elif not column.optional and column.kind in (*NUMERIC, "date") and len(present) > len(rows) / 2:
            # A row that has everything else is a row. Some programs print nothing for zero.
            odd = next((r for r in rows if column.name not in r and len(r) < len(columns) - 1), None)
            if odd is None:
                continue
            text = " ".join(c.printed for c in odd.values())
            faults.append(
                f"The line '{text}' was read as a table row but has no {column.name}. If it starts with fixed text, "
                "that text is a label with one entry for each value, using `column`"
            )
    return filled, faults
