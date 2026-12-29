"""Agents that work out a new layout from a few printed pages.

The writer proposes a layout. Code runs it on every sample and reports each word it cannot explain, until nothing is
left. A second agent, which never sees the layout, then reads some of the same pages by eye. If the two disagree
about what a value is, the layout goes back to the writer.
"""

import logging
import re
import threading
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel

from .attack import protection
from .laws import Law, mine
from .llm import Asks, ModelError
from .page import Page, join, phrases, plain
from .reader import SLACK, Cell, Column, Layout, PrintedField, Reader, Table, apply, find, fit, key, lay
from .shape import (
    CLOCK,
    by_order,
    closing,
    columns_beside,
    fixed_text,
    footings,
    headings,
    inner_text,
    is_moment,
    leftovers,
    locate,
    placed_quotes,
    settle_columns,
    widen,
)
from .values import NUMERIC, Kind, candidates

log = logging.getLogger(__name__)

MIN_PAGES = 3
SHOWN = 5  # pages the writer sees; it is tested on all of them
ROUNDS = 5
CLEAR_NAMES = {
    "invoice_number",
    "customer_name",
    "customer_address",
    "invoice_date",
    "due_date",
    "subtotal",
    "tax",
    "total",
}
GUARDED = 0.5  # share of misprints in an amount that must be noticed
WRITERS = {"writer A": 0.2, "writer B": 0.7}  # name and temperature; the second one tries bolder answers
Tell = Callable[[str, str], None]

WRITER = """You say what the values on printed business pages mean, so that code can read every later page.
You see sample pages from one program. Each line lists its phrases as [text]. Code has compared the pages and tells
you the table headings and the text that never changes. You give back:

columns: one entry for every table heading you are told, in the same order.
labels: one entry for every value outside the table that has fixed text on its left on the same line, such as
  "Due Date:" or "Total". Copy the label exactly, without the value. If the value has a fixed character glued to its
  front, as in "Invoice #A-77", the label is "Invoice" and the prefix is "#", because A- belongs to the number. If one
  label has several values that stand under table columns, give one entry for each and set `column` to that column's
  heading. A label that only some pages have belongs here too.
blocks: one entry for each other kind of value, never one per page: names and addresses, remarks, a date printed
  in a corner. Quote for EVERY sample page exactly what is printed there, joining several lines with a space, or an
  empty text if that page has none. Text that is the same on every page is not a value, unless it is a date.

Fixed text can be broken over two lines, with its value beside either one; copy it as one label.
document: what one page is, in one or two words, such as invoice or delivery note.

Every word on the pages must belong to fixed text, a heading or exactly one value.
- kind is code for identifiers without spaces, text for names and free writing, and date, money, number or percent when
  every value is one.
- free_text is true where a person can type anything: remarks, notes and item descriptions.
- Names are lower_snake_case and unique. When they apply use exactly: invoice_number, customer_name, customer_address,
  customer_id, invoice_date, due_date, reference, subtotal, tax, total, note, print_date; in the table description,
  quantity, unit_price, amount. In a name and address block, customer_name is the first line only and
  customer_address is all the lines after it. All remarks at one place are one block called note."""

CHECKER = """You read printed business pages carefully. For the page you are given, return the value of each requested
name exactly as it is printed, character for character. Use an empty string if the page does not have it. If a name is
wrong or misleading for what the page shows, still give the value that the name describes."""


class Seen(BaseModel):
    name: str
    printed: str


class ByEye(BaseModel):
    values: list[Seen]


@dataclass
class Lesson:
    reader: Reader
    laws: list[Law]
    rounds: int
    pages: int


class CannotLearn(Exception):
    def __init__(self, faults: list[str]):
        super().__init__("; ".join(faults[:3]) or "no layout found")
        self.faults = faults


class NamedColumn(BaseModel):
    heading: str
    name: str
    kind: Kind
    free_text: bool


class NamedLabel(BaseModel):
    label: str
    column: str | None
    prefix: str
    name: str
    kind: Kind
    free_text: bool


class Quote(BaseModel):
    page: int
    text: str


class NamedBlock(BaseModel):
    name: str
    kind: Kind
    free_text: bool
    quotes: list[Quote]


class Meaning(BaseModel):
    """What the writer gives back."""

    columns: list[NamedColumn]
    labels: list[NamedLabel]
    blocks: list[NamedBlock]
    document: str


def picture(page: Page, fixed: Collection[str] = ()) -> str:
    """The page as the writer sees it. A line that only goes on with the text above it says so."""
    rows = []
    above: list[tuple[float, str]] = []  # left edge and text of the phrases one line up
    for line in page.lines:
        groups = [(g[0].x0, join(g)) for g in phrases(line)]
        wrapped = all(
            any(abs(x - left) <= SLACK and re.search("[a-z]", text) for left, text in above) for x, _ in groups
        )
        in_table = len(above) >= 3 and len(groups) < len(above) / 2
        in_label = len(groups) == 1 and bool(above) and f"{above[0][1]} {groups[0][1]}" in fixed
        if wrapped and (in_table or in_label):
            rows.append("   " + " ".join(f"(goes on with the text above it: {text})" for _, text in groups))
            above = [next((g for g in groups if abs(g[0] - left) <= SLACK), (left, text)) for left, text in above]
        else:
            rows.append(" ".join(f"[{text}]" for _, text in groups))
            above = groups
    return "\n".join(rows)


def whole_code(kind: Kind, prefix: str) -> tuple[Kind, str]:
    """Letters in front of a code belong to it. INV-4200 is not number 4200, even if every page so far has INV-."""
    if kind in ("text", "code", "number") and re.search(r"[^\W\d_][-/]?$", prefix):
        return "code" if kind == "number" else kind, ""
    return kind, prefix


def build(meaning: Meaning, pages: list[Page], shown: int) -> tuple[Layout, list[str], list[str]]:
    """Turn meanings into a layout by finding where each one is. The first `shown` pages are the ones quoted from.

    Returns the layout, its faults, and what could not be placed. The last only matters if words stay unexplained.
    """
    faults: list[str] = []
    unplaced: list[str] = []
    titles, optional = headings(pages)
    named = {c.heading: c for c in meaning.columns}
    faults += [f"There is no entry in columns for the heading '{t}'" for t in titles if t not in named]
    columns = [Column(name=named[t].name, kind=named[t].kind, heading=t, free_text=named[t].free_text,
                      optional=t in optional) for t in titles if t in named]  # fmt: skip
    solid = [c for c in columns if c.kind not in ("text", "code") and not c.optional] or columns
    table = Table(columns=columns, row_start=solid[0].name) if columns else None
    if table:
        settle_columns(table, pages)
        table.in_order = by_order(table, pages)
    by_name = {c.name: c.name for c in columns} | {c.heading: c.name for c in columns}
    fields: list[PrintedField] = []
    whole = {" ".join(plain(item.label).split()) for item in meaning.labels} | set(fixed_text(pages, Layout.empty()))
    inner = inner_text(pages)
    for item in meaning.labels:
        label, hits = standing(item.label, pages, whole) if item.label not in inner else (item.label, len(pages))
        if not label:
            faults.append(f"The label '{item.label}' does not stand on its own on any page")
        elif hits:
            under = by_name.get(item.column or "")
            kind, prefix = whole_code(item.kind, item.prefix)
            fields.append(PrintedField(name=item.name, kind=kind, label=label, column=under, prefix=prefix,
                                       free_text=item.free_text, optional=hits < len(pages)))  # fmt: skip
    # Writers rarely tell the two values in "$174.00 due June 9, 2027" apart. What stands behind such a text is a date.
    fields += [
        PrintedField(name=f"{re.sub('[^a-z]+', '_', text.lower()).strip('_')}_date", kind="date", label=text)
        for text in inner
        if not any(f.label == text for f in fields)
    ]
    if table:
        share_columns(fields, table, pages)
        complete_rows(fields, table, pages)
    # A title such as "Invoice" has nothing printed next to it, so it is fixed text and not a label.
    bare = Layout(document="", fields=fields, table=table, inner=inner)
    filled = {c.name for p in pages for c in lay(bare, p).cells}
    fields = [f for f in fields if f.name in filled]
    layout = Layout(document=meaning.document, fields=fields, table=table, wording=closing(pages, titles),
                    inner=inner)  # fmt: skip
    layout.wording += fixed_text(pages, layout)
    lost: list[tuple[PrintedField, str]] = []
    for block, quotes in merged(
        [part for given in meaning.blocks for part in dates_only(given, pages[:shown])], layout.wording
    ):
        item = PrintedField(name=block.name, kind=block.kind, free_text=block.free_text)
        examples, unsure = placed_quotes(pages[:shown], quotes)
        placed = locate(layout, item, examples, unsure + pages[shown:])
        if isinstance(placed, str):
            lost.append((item, placed))
        else:
            layout.fields.append(placed)
    for item in layout.fields:
        if item.name == "customer_name" and item.area:
            item.last_line = item.first_line  # a name printed twice, or an address below it, is not part of the name
    widen(layout, pages)
    for item, reason in lost:
        # The writer saw that there are remarks but quoted them badly. What nothing else explains is what it meant.
        placed = locate(layout, item, *leftovers(layout, pages)) if item.free_text else reason
        if isinstance(placed, str):
            unplaced.append(reason)
        else:
            layout.fields.append(placed)
    layout.fields += footings(layout, pages)
    constant = [f for f in layout.fields if never_changes(layout, f, pages)]
    layout.fields = [f for f in layout.fields if f not in constant]
    layout.wording += fixed_text(pages, layout, digits=True)
    for item in layout.fields:
        if item.kind == "number" and item.name.endswith(("_number", "_no", "_id")):
            item.kind = "code"  # nobody adds up invoice numbers, and 00481 is not 481
    for column in table.columns if table else []:
        printed = [c.printed for page in pages for c in lay(layout, page).cells if key(c) == f"lines.{column.name}"]
        if column.kind in ("text", "code") and printed and all(re.fullmatch(r"\d+([.,]\d+)? ?%", p) for p in printed):
            column.kind = "percent"  # agents call it text now and then, and then no sum could use it
    used: set[str] = set()
    for item in layout.fields:
        if item.name in used:  # two values were given one name, so the later one is called after its label
            item.name = "_".join(
                re.findall(r"[a-z0-9]+", f"{item.label or 'other ' + item.name} {item.column or ''}".lower())
            )
        if item.name in used:
            faults.append(f"The name '{item.name}' is used twice outside the table")
        used.add(item.name)
    return layout, faults, unplaced


def with_only_date(meaning: Meaning, shown: list[Page], needs: tuple[str, ...]) -> None:
    """If a date is needed and every page has exactly one, it is that one, even if the writer looked past it."""
    wanted = next((n for n in needs if n.endswith("_date")), None)
    entries = [*meaning.blocks, *(item for item in meaning.labels if standing(item.label, shown, set())[1])]
    if not wanted or any(e.name == wanted for e in [*entries, *meaning.columns]):
        return
    dates = [[w.text for w in page.words if candidates("date", w.text)] for page in shown]
    if all(len(found) == 1 for found in dates):
        meaning.labels = [item for item in meaning.labels if item.kind != "date"]
        meaning.blocks = [block for block in meaning.blocks if block.kind != "date"]
        quotes = [Quote(page=n, text=found[0]) for n, found in enumerate(dates, 1)]
        meaning.blocks.append(NamedBlock(name=wanted, kind="date", free_text=False, quotes=quotes))


def dates_only(block: NamedBlock, shown: list[Page]) -> list[NamedBlock]:
    """Writers quote a date together with what stands around it, such as "Page 1 of 1  14/12/2026 09:15"."""
    found = []
    for quote in block.quotes if block.kind == "date" else []:
        words = plain(quote.text).split()
        spans = [(i, j) for i in range(len(words)) for j in range(i + 1, min(i + 4, len(words) + 1))]
        dates = [" ".join(words[i:j]) for i, j in spans if candidates("date", " ".join(words[i:j]))]
        if len(dates) == 1 and 0 < quote.page <= len(shown):
            behind = re.search(
                re.escape(dates[0]) + r" +(\S+)", "\n".join(join(x) for x in shown[quote.page - 1].lines)
            )
            found.append((quote.page, dates[0], behind[1] if behind else ""))
    if not found or len(found) < sum(bool(q.text.strip()) for q in block.quotes):
        return [block]
    days = block.model_copy(update={"quotes": [Quote(page=page, text=day) for page, day, _ in found]})
    if not all(CLOCK.fullmatch(time) for _, _, time in found):
        return [days]
    times = [Quote(page=page, text=time) for page, _, time in found]
    return [days, NamedBlock(name=f"{block.name}_time", kind="code", free_text=False, quotes=times)]


def share_columns(fields: list[PrintedField], table: Table, pages: list[Page]) -> None:
    """One label with several values, but the writer did not say under which columns: they are meant left to right."""
    for label in {f.label for f in fields}:
        same = [f for f in fields if f.label == label]
        if len(same) < 2 or any(f.column for f in same):
            continue
        for columns in {tuple(columns_beside(table, page, label or "")) for page in pages}:
            if len(columns) == len(same):
                for item, column in zip(same, columns, strict=True):
                    item.column = column


def complete_rows(fields: list[PrintedField], table: Table, pages: list[Page]) -> None:
    """A line of subtotals has a value under several columns. Add those the writer left out, called after the column."""
    for label in {f.label for f in fields if f.label}:
        known = {f.column for f in fields if f.label == label}
        beside = [columns_beside(table, page, label) for page in pages]
        if known == {None}:  # the writer gave the first value only
            if any(len(columns) < 2 for columns in beside) or not all(beside):
                continue
            beside = [columns[1:] for columns in beside]
        kinds: dict[str, Kind] = {c.name: c.kind for c in table.columns}
        for column in dict.fromkeys(c for columns in beside for c in columns if c not in known):
            name = "_".join(re.findall(r"[a-z0-9]+", f"{label} {column}".lower()))
            everywhere = all(column in columns for columns in beside)
            missing = PrintedField(name=name, kind=kinds[column], label=label, column=column, optional=not everywhere)
            fields.append(missing)


def standing(label: str, pages: list[Page], whole: set[str]) -> tuple[str, int]:
    """How a label is really printed, and on how many pages. A label that is only a piece of another one is on none."""
    plainly = " ".join(plain(label).split())
    for text in (plainly, f"{plainly}:"):  # the colon is often left out
        # "Grand Total" with a currency sign behind it is still the same label, so only more letters make a longer one.
        longer = [w for w in whole if f" {text} " in f" {w} " and re.search(r"[^\W\d_]", w.replace(text, "", 1))]
        hits = sum(bool(find(p, text, set())) for p in pages)
        if hits:
            alone = 0
            for page in pages:
                taken = {w.id for w_text in longer for _, words in find(page, w_text, set()) for w in words}
                alone += bool(find(page, text, taken))
            return text, alone
    return "", 0


def never_changes(layout: Layout, item: PrintedField, pages: list[Page]) -> bool:
    """A text that is the same on every page, such as payment terms, is part of the form and nobody typed it."""
    texts = [{c.printed for c in lay(layout, page).cells if c.name == item.name} for page in pages]
    values = set().union(*texts)
    return item.kind in ("text", "code") and all(texts) and len(values) == 1 and not is_moment(*values)


def merged(blocks: list[NamedBlock], wording: list[str]) -> list[tuple[NamedBlock, dict[int, str]]]:
    """One entry per name, without the fixed text that stands before or after a quote."""
    result: dict[str, tuple[NamedBlock, dict[int, str]]] = {}
    for block in blocks:
        _, quotes = result.setdefault(block.name, (block, {}))
        for quote in block.quotes:
            text = plain(quote.text)
            for fixed in wording:
                text = text.strip().removeprefix(fixed).removesuffix(fixed)
            words = text.split()
            if block.name == "customer_name" and words[: len(words) // 2] == words[len(words) // 2 :]:
                words = words[: len(words) // 2]  # printed twice, above an address for example
            text = " ".join(words)
            if len(text) > len(quotes.get(quote.page, "")):
                quotes[quote.page] = text
    return list(result.values())


def _unnamed(titles: list[str], optional: set[str]) -> Table | None:
    columns = [Column(name=t, kind="text", heading=t, optional=t in optional) for t in titles]
    return Table(columns=columns, row_start=titles[0]) if titles else None


def known_facts(pages: list[Page]) -> str:
    titles, optional = headings(pages)
    fixed = fixed_text(pages, Layout(document="", fields=[], table=_unnamed(titles, optional))) + inner_text(pages)
    return (f"Table headings: {' | '.join(titles) or 'no table found'}\n"
            f"Headings that some pages leave out: {' | '.join(t for t in titles if t in optional) or 'none'}\n"
            f"Text on every page: {' | '.join(dict.fromkeys([*fixed, *closing(pages, titles)]))}")  # fmt: skip


def short(faults: list[str]) -> list[str]:
    """The same fault on many pages is one fault."""
    first: dict[str, str] = {}
    for fault in faults:
        first.setdefault(fault.partition(": ")[2] if fault.startswith("Page ") else fault, fault)
    return list(first.values())


def varied(pages: list[Page], count: int) -> list[Page]:
    """Pages that differ most in length teach more than pages that look alike."""
    ordered = sorted(pages, key=lambda p: len(p.words))
    if len(ordered) <= count:
        return ordered
    return [ordered[round(i * (len(ordered) - 1) / (count - 1))] for i in range(count)]


def learn(model: Asks, pages: list[Page], printed_on: date | None = None, needs: tuple[str, ...] = (),
          tell: Tell = lambda who, what: None) -> Lesson:  # fmt: skip
    """Learn one layout from pages that share it. `needs` names values that the work afterwards cannot do without.

    Several writers work separately. The first layout that passes every check is taken and the others stop. If none
    passes, they get one fresh start.
    """
    if len(pages) < MIN_PAGES:
        raise CannotLearn([f"{len(pages)} pages are too few to tell fixed text from values; {MIN_PAGES} are needed"])
    try:
        return _race(model, pages, printed_on or date.today(), needs, tell)
    except CannotLearn as failure:  # writers can get stuck in their own corrections, which a fresh start does not have
        log.warning("starting afresh: %s", failure)
        tell("tester", "No layout passed, so the writers start afresh")
        return _race(model, pages, printed_on or date.today(), needs, tell)


def _race(model: Asks, pages: list[Page], printed_on: date, needs: tuple[str, ...], tell: Tell) -> Lesson:
    done = threading.Event()
    weak: list[list[str]] = []  # what no check would notice in the layouts so far, shared by the writers
    failure = CannotLearn([])
    with ThreadPoolExecutor(len(WRITERS)) as pool:
        jobs = [
            pool.submit(_write, model, pages, printed_on, needs, temperature, done, weak, name, tell)
            for name, temperature in WRITERS.items()
        ]
        for job in as_completed(jobs):
            error = job.exception()
            if error is None:
                done.set()
                return job.result()
            if not isinstance(error, CannotLearn | ModelError):
                log.error("a writer stopped", exc_info=error)
            if not done.is_set():
                failure = error if isinstance(error, CannotLearn) else CannotLearn([str(error)])
    raise failure


def _write(model: Asks, pages: list[Page], printed_on: date, needs: tuple[str, ...], temperature: float,
           done: threading.Event, weak: list[list[str]], name: str, tell: Tell) -> Lesson:  # fmt: skip
    """One writer: propose a layout, let code test it, correct it, and have the checker agree."""
    shown = varied(pages, SHOWN)
    fixed = fixed_text(pages, Layout.empty())
    samples = "\n\n".join(f"Page {i}\n{picture(p, fixed)}" for i, p in enumerate(shown, 1))
    messages = [
        {"role": "system", "content": WRITER},
        {"role": "user", "content": f"{samples}\n\n{known_facts(pages)}"},
    ]
    ordered = shown + [p for p in pages if not any(p is s for s in shown)]
    best: tuple[int, Meaning, list[str]] | None = None
    spare: Lesson | None = None
    faults: list[str] = []
    for attempt in range(1, ROUNDS + 1):
        if done.is_set():
            break
        tell(name, "Describing the layout" if attempt == 1 else "Correcting the layout")
        meaning = model.ask(Meaning, messages, temperature=temperature)
        with_only_date(meaning, shown, needs)
        layout, faults, unplaced = build(meaning, ordered, len(shown))
        reader, unread = fit(layout, ordered, printed_on)
        if unread:
            faults += unplaced + short(unread)
        seen: list[dict[str, str]] = []
        if not faults:
            names = {f.name for f in layout.fields} & CLEAR_NAMES | set(needs)
            seen = [by_eye(model, page, names) for page in (shown[0], shown[-1])]
            if settle_names(layout, seen, [shown[0], shown[-1]]):
                reader, unread = fit(layout, ordered, printed_on)
                faults += short(unread)
        always = {f.name for f in layout.fields if not f.optional}
        if not any(f.kind == "text" and not f.free_text for f in layout.fields):
            always.add("customer_name")  # all pages went to the same one, so it is fixed text, and others will be held
        faults += [
            f"Every page needs a value called '{n}'. Name the one that all pages have" for n in needs if n not in always
        ]
        if faults:
            tell("tester", f"{name}: {len(faults)} faults, first: {faults[0]}")
        else:
            faults = objections(reader, seen, [shown[0], shown[-1]])
            verdict = f"disagrees. {faults[0]}" if faults else "read the pages by eye and agrees"
            tell("checker", f"{name}: {verdict}")
        if not faults:
            laws = mine([apply(reader, p) for p in ordered])
            lesson = Lesson(reader, laws, attempt, len(pages))
            faults = unguarded(reader, laws, ordered)
            if not faults or faults in weak:  # the same complaint again is about the pages and not about the layout
                return lesson
            weak.append(faults)
            spare = spare or lesson
            tell("tester", f"{name}: {faults[0]}")
        if best is None or len(faults) <= best[0]:  # a correction can also make things worse
            best = (len(faults), meaning, faults)
        advice = "Code tried this on all sample pages. Fix these faults and answer again in full:\n"
        messages = [
            *messages[:2],
            {"role": "assistant", "content": best[1].model_dump_json()},
            {"role": "user", "content": advice + "\n".join(best[2][:20])},
        ]
    if spare and not done.is_set():  # some documents have no sums at all, so this is the best there is
        return spare
    raise CannotLearn(faults)


def unguarded(reader: Reader, laws: list[Law], pages: list[Page]) -> list[str]:
    """Amounts that could be changed without any check noticing. A layout that explains every word can still be weak.

    Pages that lack some columns or fields are looked at apart, because a check that needs those does not protect them.
    """
    readings = [apply(reader, page) for page in pages]
    customers = {c.printed for r in readings for c in r.cells if c.name == "customer_name"}
    variants: dict[frozenset[str], list[Page]] = {}
    for page, reading in zip(pages, readings, strict=True):
        amounts = frozenset(key(c) for c in reading.cells if c.kind in NUMERIC)
        variants.setdefault(amounts, []).append(page)
    table = reader.layout.table
    wanted = {"total"} if any(f.name == "total" for f in reader.layout.fields) else set()
    wanted |= {f"lines.{c.name}" for c in table.columns if c.kind == "money" or c.name == "amount"} if table else set()
    weak = set()
    for printed, alike in variants.items():
        shares = {p.name: p.caught / p.tried for p in protection(reader, laws, alike, customers)}
        weak |= {n for n in wanted if shares.get(n, 0.0) < GUARDED and (n in printed or n == "total")}
    return [
        f"A changed '{name.removeprefix('lines.')}' would go unnoticed, because no sum ties it to the other values. "
        "Check that every amount is its own value with the right kind and that no subtotal is read as a table row"
        for name in sorted(weak)
    ]


def by_eye(model: Asks, page: Page, names: set[str]) -> dict[str, str]:
    """What an agent that sees only the page finds under each name."""
    messages = [
        {"role": "system", "content": CHECKER},
        {"role": "user", "content": f"Names: {', '.join(sorted(names))}\n\n{page.text()}"},
    ]
    return {v.name: " ".join(plain(v.printed).split()) for v in model.ask(ByEye, messages, "low").values}


def settle_names(layout: Layout, seen: list[dict[str, str]], pages: list[Page]) -> bool:
    """Give a clear name to the value that the checker sees under it on every page it read. True if a name moved.

    "Number" beside a patient's name is easily taken for a patient number, and then no correction by the writer helps.
    """
    printed = [{c.name: c for c in lay(layout, page).cells if c.row is None} for page in pages]
    moved = False
    for name in sorted(set().union(*seen) & CLEAR_NAMES):
        texts = [found.get(name, "") for found in seen]
        fitting = [
            f
            for f in layout.fields
            if all(t and f.name in c and same(c[f.name], t) for t, c in zip(texts, printed, strict=True))
        ]
        if len(fitting) != 1 or fitting[0].name == name:
            continue
        for other in layout.fields:
            if other.name == name:
                own = "_".join(re.findall(r"[a-z0-9]+", (other.label or "").lower()))
                taken = {f.name for f in layout.fields}
                other.name = own if own and own not in taken else f"other_{name}"
        fitting[0].name = name
        if name == "invoice_number":
            fitting[0].kind = "code"
        printed = [{c.name: c for c in lay(layout, page).cells if c.row is None} for page in pages]
        moved = True
    return moved


def objections(reader: Reader, seen: list[dict[str, str]], pages: list[Page]) -> list[str]:
    """Where the checker sees something else than the reader.

    Only names with one clear meaning are compared. Under a name the writer made up, two careful readers can rightly
    see different values.
    """
    faults = []
    for page, found in zip(pages, seen, strict=True):
        for cell in apply(reader, page).cells:
            other = found.get(cell.name, "").removeprefix(cell.prefix) if cell.row is None else ""
            known = cell.name not in CLEAR_NAMES or other in reader.layout.wording
            if other and not known and not agree(cell, other):
                faults.append(f"{cell.name}: the layout reads '{cell.printed}', a careful reader sees '{other}'")
    return faults


def same(cell: Cell, other: str) -> bool:
    return other.removeprefix(cell.prefix) == cell.printed


def agree(cell: Cell, other: str) -> bool:
    """Whether two readings mean the same print. A missing currency sign or a line more of a text is no disagreement."""
    if cell.kind in NUMERIC:
        return [c for c in other if c.isdigit()] == [c for c in cell.printed if c.isdigit()]
    if cell.kind == "text":
        return other in cell.printed or cell.printed in other
    return other == cell.printed
