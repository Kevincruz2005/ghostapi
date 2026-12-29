"""What code can work out about a layout by comparing sample pages.

Agents are good at saying what a value means and poor at saying where it is. So an agent only names things and quotes
examples. Finding the fixed text, the table and the area that holds every quoted example is done here.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterator
from itertools import product

from .page import SAME_LINE, Page, Word, join, phrases
from .reader import (
    NUMBER,
    SLACK,
    TABLE,
    Area,
    Column,
    Layout,
    PrintedField,
    Table,
    _Run,
    find,
    lay,
    present,
    stacks,
)
from .values import NUMERIC, Kind, candidates

CLOCK = re.compile(r"\d\d?:\d\d(:\d\d)?")
Example = tuple[Page, str]  # a page and the text the field has on it, empty if it is not there


def headings(pages: list[Page]) -> tuple[list[str], set[str]]:
    """The headings of the table, and those that only some pages have."""
    everywhere: Counter[tuple[str, ...]] = Counter()
    possible: list[set[tuple[str, ...]]] = []
    for page in pages:
        found = set()
        for i, height in product(range(len(page.lines)), (1, 2, 3)):
            block = page.lines[i : i + height]
            groups = tuple(" ".join(w.text for w in g) for g in stacks([w for line in block for w in line]))
            if len(groups) >= 3 and not any(c.isdigit() for g in groups for c in g):
                found.add(groups)
        everywhere.update(found)
        possible.append(found)
    # A name or a remark right above the headings is not a part of them, and it is another one on every page. Of two
    # equally wide readings the longer one also has the second line of stacked headings.
    seen = Counter(
        max(found, key=lambda h: (len(h), everywhere[h] > 1, len(" ".join(h)))) for found in possible if found
    )
    repeated = [h for h, n in seen.items() if n > 1 or len(pages) < 4]
    if not repeated:
        return [], set()
    widest = max(repeated, key=lambda h: (len(h), seen[h]))
    loose = [Column(name=h, kind="text", heading=h, optional=True) for h in widest]
    variants = [h for h in seen if present(loose, list(h))]
    return list(widest), {h for h in widest if any(h not in v for v in variants)}


def fixed_text(pages: list[Page], layout: Layout, *, digits: bool = False) -> list[str]:
    """Text that stands on every page and is not already explained by the layout.

    Text with digits, such as an address in a letterhead, only counts once everything else has been explained. Until
    then it could still turn out to be a value that happened not to change. A date or a time never counts.
    """
    taken = [_prepared(layout, page)[1] for page in pages]
    texts = {
        join(run)
        for page, used in zip(pages[:5], taken, strict=False)
        for line in page.lines
        for group in phrases([w for w in line if w.id not in used])
        for run in _runs(group, is_moment if digits else _has_digit)
    }
    whole = [t for t in texts if all(find(p, t, used) for p, used in zip(pages, taken, strict=True))]
    return sorted(t for t in whole if not any(t != other and f" {t} " in f" {other} " for other in whole))


def inner_text(pages: list[Page]) -> list[str]:
    """Fixed text within a phrase that follows a value and touches a date, as in "F2616 du 10/05/2027"."""
    found: list[set[str]] = []
    for page in pages:
        texts = set()
        for group in (g for line in page.lines for g in phrases(line)):
            days = [
                (i, k)
                for i in range(len(group))
                for k in range(i + 1, min(i + 4, len(group) + 1))
                if candidates("date", join(group[i:k]))
            ]
            for start, end in days:
                texts.add(join(group[end:]))
                before = next((i for i in range(start, 0, -1) if _has_digit(group[i - 1].text)), start)
                texts.add(join(group[before:start]))
        found.append({t for t in texts if re.search(r"[^\W\d_]{2}", t) and not _has_digit(t)})
    return sorted(set.intersection(*found)) if found else []


def closing(pages: list[Page], titles: list[str]) -> list[str]:
    """Fixed lines below the table, such as "End of report". Without them the table would not know where it ends.

    A line that begins with a label, such as "Total due:", is no row either.
    """
    below: list[set[str]] = []
    for page in pages:
        full = [i for i, line in enumerate(page.lines) if len(phrases(line)) > max(1, len(titles) / 2)]
        after = page.lines[full[-1] + 1 :] if titles and full else []
        starts = [join(phrases(line)[0]) for line in page.lines[full[0] + 1 :]] if titles and full else []
        below.append({join(line) for line in after if len(phrases(line)) == 1} | {t for t in starts if t[-1] == ":"})
    return sorted(t for t in set.intersection(*below) if not _has_digit(t)) if below else []


def _has_digit(text: str) -> bool:
    return any(c.isdigit() for c in text)


def is_moment(text: str) -> bool:
    """A date or a time of day. Samples printed in the same minute share it, and later pages do not."""
    return bool(CLOCK.fullmatch(text) or candidates("date", text))


def _runs(group: list[Word], stops: Callable[[str], bool]) -> Iterator[list[Word]]:
    """Beginnings of a phrase, longest first, up to its first word that cannot be fixed text."""
    stop = next((i for i, w in enumerate(group) if stops(w.text)), len(group))
    yield from (group[:end] for end in range(stop, 0, -1))


def placed_quotes(pages: list[Page], quotes: dict[int, str]) -> tuple[list[Example], list[Page]]:
    """Match quotes to the pages they are really on, since agents mix up page numbers and overlook text.

    Pages where no quote is found are returned separately. They show what an area should explain, not what it reads.
    """
    texts = sorted({t for t in quotes.values() if t}, key=len, reverse=True)
    examples, unsure = [], []
    for number, page in enumerate(pages, 1):
        quoted = quotes.get(number)
        if quoted and _words(page, quoted):
            examples.append((page, quoted))
        elif other := next((t for t in texts if _words(page, t)), None):
            examples.append((page, other))
        else:
            unsure.append(page)
    return examples, unsure


def locate(layout: Layout, item: PrintedField, examples: list[Example], others: list[Page]) -> PrintedField | str:
    """Find an area that gives exactly the quoted text on every quoted page, and explains the most on the others.

    Returns what is wrong if there is none.
    """
    found = [(page, text, _words(page, text)) for page, text in examples if text]
    if not found or any(words is None for _, _, words in found):
        return f"'{item.name}': not every quoted text is printed like that in one place"
    if labelled := _beside(layout, item, examples, found, others):
        return labelled
    left = min(w.x0 for _, _, words in found for w in words or [])
    right = max(w.x1 for _, _, words in found for w in words or [])
    runs = [(*_prepared(layout, page), text) for page, text in examples]
    rest = [_prepared(layout, page) for page in others]
    width = max(page.width for page, _ in examples)
    shared = [t for t in runs[0][0].anchors if all(t in run.anchors for run, *_ in [*runs, *rest])]
    anchors = [None, TABLE, *shared]
    lines = [(1, None), (1, 1), (2, None), (2, 2), (3, None), (3, 3)]
    spans = [(0, width), (left, width), (0, right), (left, width / 2), (left, right)]
    fitting: list[tuple[int, int, PrintedField]] = []
    for (x0, x1), (first, last), before, after in product(spans, lines, anchors, anchors):
        if x0 > left + SLACK or x1 < right - SLACK or after == TABLE:
            continue
        guess = item.model_copy(update={
            "area": Area(x0=round(x0, 1), x1=round(x1, 1), after=after, before=before),
            "first_line": first, "last_line": last,
        })  # fmt: skip
        if all(_gives(run, taken, placed, guess)[0] == text for run, taken, placed, text in runs):
            explained = sum(_gives(run, taken, placed, guess)[1] for run, taken, placed in rest)
            fitting.append((-explained, len(fitting), guess))
    if not fitting:
        fitting = [(0, 0, guess) for guess in _at_heights(item, examples, runs, shared, width)]
    if fitting:
        best = min(fitting, key=lambda f: f[:2])[2]
        best.optional = not all(_gives(run, taken, placed, best)[1] for run, taken, placed, *_ in [*runs, *rest])
        return best
    return (
        f"'{item.name}': no area gives exactly the quoted texts. Check every page: quote all lines that belong to it, "
        "none that belong to a label, fixed text or another value, and an empty text if the page has none"
    )


def _at_heights(
    item: PrintedField, examples: list[Example], runs: list, anchors: list[str], width: float
) -> Iterator[PrintedField]:
    """Old programs fill in forms that had their labels printed already, so a value may only have a fixed place."""
    for anchor in [TABLE, *anchors]:
        spots: list[list[tuple[float, float, float, str | None]]] = []
        for (page, text), (run, *_) in zip(examples, runs, strict=True):
            start = run.line_of(anchor)
            if start is None:
                break
            if text:
                spots.append([
                    (line[i].y - page.lines[start][0].y, line[i].x0, line[n - 1].x1,
                     run.column_of(line[i:n]) if run.columns else None)
                    for line in page.lines for i in range(len(line)) for n in range(i + 1, len(line) + 1)
                    if join(line[i:n]) == text
                ])  # fmt: skip
        else:
            for drop, _, _, column in spots[0] if spots else []:
                same = [next((s for s in page if abs(s[0] - drop) <= SAME_LINE), None) for page in spots]
                if not all(same):
                    continue
                left, right = min(s[1] for s in same if s), max(s[2] for s in same if s)
                ends = [(0, width, None), (0, width, column), (left, width, None), (left, right, None)]
                for a, b, under in ends:
                    area = Area(x0=round(a, 1), x1=round(b, 1), after=anchor, drop=round(drop, 1))
                    guess = item.model_copy(update={"area": area, "column": under, "first_line": 1, "last_line": 1})
                    if all(_gives(run, taken, placed, guess)[0] == text for run, taken, placed, text in runs):
                        yield guess


def settle_columns(table: Table, pages: list[Page]) -> None:
    """Remember where the headings stand if they stand there on every page."""
    places: dict[str, set[tuple[float, float]]] = {c.name: set() for c in table.columns}
    for page in pages:
        run = _Run(Layout(document="", fields=[], table=table), page)
        run.headings()
        for name, place in run.columns.items():
            places[name].add(place)
    if all(len(found) == 1 for found in places.values()):
        for column in table.columns:
            column.place = min(places[column.name])


def by_order(table: Table, pages: list[Page]) -> bool:
    """Headings can be centred over values that are not. A row without gaps still shows which value is whose."""
    names = [c.name for c in table.columns]
    for page in pages:
        run = _Run(Layout(document="", fields=[], table=table), page)
        run.headings()
        for line in page.lines[run.table_lines[1] :] if run.table_lines and len(run.columns) == len(names) else []:
            found = [run.column_of(group) for group in phrases(line)]
            if len(found) == len(names) and found != names:
                return True
    return False


def footings(layout: Layout, pages: list[Page]) -> list[PrintedField]:
    """Amounts without a label below the table, such as sums on a printed form, called after the column they are in."""
    shared = [t for t in _prepared(layout, pages[0])[0].anchors if all(t in lay(layout, p).places for p in pages)]
    found: dict[tuple[str, int, str], int] = {}
    for page in pages:
        run = _prepared(layout, page)[0]
        loose = [[w for w in line if w.id not in run.taken] for line in page.lines]
        for group in (g for line in loose if line for g in phrases(line) if run.columns and NUMBER.fullmatch(join(g))):
            for anchor in shared:
                drop = group[0].y - page.lines[run.anchors[anchor]][0].y
                spot = (anchor, round(drop), run.column_of(group))
                found[spot] = found.get(spot, 0) + 1
    if not found:
        return []
    kinds: dict[str, Kind] = {c.name: c.kind for c in layout.table.columns} if layout.table else {}
    steady = min(shared, key=lambda a: sum(b == a for b, _, _ in found))  # the text that keeps the same distance
    spots = sorted((drop, column, n) for (anchor, drop, column), n in found.items() if anchor == steady)
    fields = []
    for drop, column, n in spots:
        number = 1 + sum(f.column == column for f in fields)
        area = Area(x0=0, x1=pages[0].width, after=steady, drop=drop)
        # Above or beside the table an amount can also stand under a column of texts.
        numeric = kinds[column] in NUMERIC
        name, kind = (f"{column}_below_{number}", kinds[column]) if numeric else (f"amount_{number}", "money")
        fields.append(PrintedField(name=name, kind=kind, area=area, column=column,
                                   last_line=1, optional=n < len(pages)))  # fmt: skip
    return fields


def _beside(
    layout: Layout, item: PrintedField, examples: list[Example], found: list, others: list[Page]
) -> PrintedField | None:
    """Agents sometimes quote a value without saying that it has a label. Find the label they left out."""
    labels, columns = set(), set()
    for page, _, words in found:
        line = next(line for line in page.lines if words[0] in line)
        first = phrases(line)[0]
        if words[0] in first or any(c.isdigit() for c in join(first)):
            return None
        labels.add(join(first))
        run = _prepared(layout, page)[0]
        columns.add(run.column_of(words) if run.columns else None)
    if len(labels) != 1:
        return None
    label = labels.pop()
    for column in (None, *columns):
        guess = item.model_copy(update={"label": label, "column": column})
        trial = layout.model_copy(update={"fields": [*layout.fields, guess]})
        cells = [[c for c in lay(trial, page).cells if c.name == item.name] for page, _ in examples]
        if all((c[0].printed if c else "") == text for c, (_, text) in zip(cells, examples, strict=True)):
            guess.optional = not all(find(page, label, set()) for page in [*(p for p, _ in examples), *others])
            return guess
    return None


def widen(layout: Layout, pages: list[Page]) -> None:
    """Agents skip a line that repeats the one above, such as a name printed twice. Give it to the field below it."""
    wording = layout.wording
    layout.wording = wording + fixed_text(pages, layout, digits=True)  # a house number in a letterhead is no such line
    for number, item in enumerate(layout.fields):
        if not item.area or item.kind != "text" or item.last_line == item.first_line:
            continue
        starts = [None, *(t for t in lay(layout, pages[0]).places if t != item.area.after)]
        larger = [{"first_line": n} for n in range(1, item.first_line)]
        larger += [{"area": item.area.model_copy(update={"after": start}), "first_line": 1} for start in starts]
        fewest = _unexplained(layout, pages)
        for change in larger if fewest else []:
            layout.fields[number] = item.model_copy(update=change)
            left = _unexplained(layout, pages)
            if left < fewest:
                fewest, item = left, layout.fields[number]
        layout.fields[number] = item
    layout.wording = wording


def columns_beside(table: Table, page: Page, label: str) -> list[str]:
    """The table columns that have a value on the line of this label."""
    run = _Run(Layout(document="", fields=[], table=table, wording=[label]), page)
    run.frame()
    if label not in run.anchors or not run.columns:
        return []
    line = [w for w in page.lines[run.anchors[label]] if w.id not in run.out.fixed]
    return [run.column_of(group) for group in phrases(line)]


def leftovers(layout: Layout, pages: list[Page]) -> tuple[list[Example], list[Page]]:
    """What the layout does not explain, as if someone had quoted it, and the pages where nothing is left."""
    examples, clean = [], []
    for page in pages:
        loose = {i for p in lay(layout, page).problems if p.kind == "unexplained" for i in p.words}
        if loose:
            examples.append((page, join([w for line in page.lines for w in line if w.id in loose])))
        else:
            clean.append(page)
    return examples, clean


def _unexplained(layout: Layout, pages: list[Page]) -> int:
    return sum(len(lay(layout, page).problems) for page in pages)


def _prepared(layout: Layout, page: Page) -> tuple[_Run, set[int], set[int]]:
    """A run in which everything known so far has claimed its words."""
    run = _Run(layout, page)
    run.frame()
    for other in layout.fields:
        if not other.label:
            run.placed(other)
    return run, set(run.taken), set(run.by_place)


def _gives(run: _Run, taken: set[int], placed: set[int], guess: PrintedField) -> tuple[str, int]:
    """What the guess reads on this page, and how many words that is."""
    run.taken, run.by_place, before = set(taken), set(placed), len(run.out.cells)
    run.placed(guess)
    cells = run.out.cells[before:]
    del run.out.cells[before:]
    return (cells[0].prefix + cells[0].printed, len(cells[0].words)) if cells else ("", 0)


def _words(page: Page, text: str) -> list[Word] | None:
    """The words of a quoted text, which may run over several lines at about the same left edge."""
    wanted = text.replace(" ", "")
    for index, line in enumerate(page.lines):
        for i in range(len(line)):
            picked: list[Word] = []
            for later in page.lines[index : index + 12]:
                aligned = (k for k, w in enumerate(later) if abs(w.x0 - line[i].x0) <= SLACK)
                start = i if later is line else next(aligned, None)
                if start is None:
                    continue
                for word in later[start:]:
                    if not wanted.startswith("".join(w.text for w in picked) + word.text):
                        break
                    picked.append(word)
                    if "".join(w.text for w in picked) == wanted:
                        return picked
    return None
