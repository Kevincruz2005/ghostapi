"""Find the arithmetic a layout always obeys, by looking at sample pages.

Nobody tells GhostAPI that net plus tax is the total. It tries small equations over the numbers a layout prints and
keeps those that hold on every sample and are not trivially true. A later page that breaks one is not acted on.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from itertools import chain, combinations, permutations

from pydantic import BaseModel

from .reader import Cell, Problem, Reading
from .values import NUMERIC

CENT = Decimal("0.011")  # rounding to a cent
HALF = Decimal("0.0051")  # what is left if only the result was rounded
MIN_WITNESSES = 2  # samples that must show a sum with numbers that could have broken it; to the cent is no accident
LONG = 3  # most values in one sum
MIN_DAYS = 3  # samples for an order of dates, which a few pages can show by accident


class Law(BaseModel, frozen=True):
    """`result` equals an expression over `parts`. `lines.` marks table columns, and - a part that is taken away."""

    form: str  # which kind of equation; __str__ lists them
    parts: tuple[str, ...]
    result: str
    exact: bool = False  # true to the cent on every sample, so that a difference of one cent is a misprint
    gaps: bool = False  # samples showed that a part which is not printed counts as nothing

    def allows(self, difference: Decimal, rows: int) -> bool:
        if self.exact:
            return abs(difference) <= HALF
        return abs(difference) <= CENT * (max(1, rows) if self.form == "column sum" else 1)

    def __str__(self) -> str:
        p, r = [n.removeprefix("lines.") for n in self.parts], self.result.removeprefix("lines.")
        return {
            "same": f"{r} = {p[0]}",
            "plus": f"{r} = {' + '.join(p)}".replace("+ -", "- "),
            "share": f"{r} = {p[0]} x {p[-1]}",
            "row plus": f"in every row, {r} = {' + '.join(p)}",
            "column sum": f"{r} = the {p[0]} column added up",
            "times": f"in every row, {r} = {' x '.join(p[:2])}",
            "discounted": f"in every row, {r} = {' x '.join(p[:2])} less {p[-1]}",
            "taxed": f"in every row, {r} = {p[0]} x {p[-1]}",
            "not after": f"{p[0]} is not after {r}",
            "repeats": f"in every row, {p[0]} is the same as {r}",
        }[self.form]


Numbers = dict[str, Decimal]


def _numbers(reading: Reading) -> tuple[Numbers, list[Numbers]]:
    single: Numbers = {}
    rows: dict[int, Numbers] = {}
    for cell in reading.cells:
        if cell.kind not in NUMERIC:
            continue
        value = cell.value if isinstance(cell.value, Decimal) else Decimal(0)
        if cell.row is None:
            single[cell.name] = value
        else:
            rows.setdefault(cell.row, {})[f"lines.{cell.name}"] = value
    return single, [rows[i] for i in sorted(rows)]


def _sides(law: Law, single: Numbers, rows: list[Numbers]) -> Iterator[tuple[Decimal, Decimal, bool]]:
    """Left side, right side, and whether the numbers were able to break the law."""
    if law.form in ("same", "plus"):
        printed = [p for p in law.parts if p.removeprefix("-") in single]
        if law.result in single and (len(printed) == len(law.parts) or (law.gaps and printed)):
            values = [-single[p[1:]] if p.startswith("-") else single[p] for p in printed]
            yield single[law.result], sum(values, Decimal(0)), sum(map(bool, values)) >= min(2, len(law.parts))
    elif law.form == "share":
        if law.result in single and all(p in single for p in law.parts):
            base, share = (single[p] for p in law.parts)
            yield single[law.result], base * share / 100, bool(base and share)
    elif law.form == "column sum":
        column = [row[law.parts[0]] for row in rows if law.parts[0] in row]
        if law.result in single and column:
            yield single[law.result], sum(column, Decimal(0)), len(column) > 1 and any(column)
    else:
        for row in rows:
            if law.result not in row or any(p not in row for p in law.parts):
                continue
            v = [row[p] for p in law.parts]
            match law.form:
                case "row plus":
                    yield row[law.result], sum(v, Decimal(0)), all(v)
                case "times":
                    yield row[law.result], v[0] * v[1], v[0] != 1 and v[1] != 1
                case "discounted":
                    yield row[law.result], v[0] * v[1] * (1 - v[2] / 100), v[2] != 0
                case "taxed":
                    yield row[law.result], v[0] * v[1] / 100, v[1] != 0


def check(laws: list[Law], reading: Reading) -> list[Problem]:
    """One problem for every law the page breaks."""
    single, rows = _numbers(reading)
    problems = []
    for law in laws:
        if law.form == "repeats":
            one = next((c for c in reading.cells if c.row is None and c.name == law.result), None)
            for cell in reading.cells:
                if one and f"lines.{cell.name}" == law.parts[0] and cell.row is not None and cell.value != one.value:
                    message = f"{law}, but the page has {cell.printed} against {one.printed}"
                    problems.append(Problem("broken law", message, one.words + cell.words))
            continue
        if law.form == "not after":
            days = {c.name: c for c in reading.cells if c.kind == "date" and c.row is None and c.value}
            first, last = days.get(law.parts[0]), days.get(law.result)
            if first and last and first.value > last.value:  # type: ignore[operator]
                problems.append(Problem("broken law", f"{law}, but the page says otherwise", first.words + last.words))
            continue
        for number, (left, right, _) in enumerate(_sides(law, single, rows)):
            if not law.allows(left - right, len(rows)):
                row = number if law.result.startswith("lines.") else None
                names = {n.removeprefix("lines.").removeprefix("-") for n in (law.result, *law.parts)}
                words = [w for c in reading.cells if c.name in names and (row is None or c.row == row) for w in c.words]
                problems.append(Problem("broken law", f"{law}, but the page has {left} against {right:.2f}", words))
    return problems


def _is_amount(cell: Cell) -> bool:
    return cell.kind == "money" or (cell.kind == "number" and bool(re.search(r"[.,]\d\d$", cell.printed)))


def mine(readings: list[Reading]) -> list[Law]:
    """Laws that hold on every sample and were put to the test by at least a few of them."""
    pages = [_numbers(r) for r in readings]
    # Go by how a value is printed: a writer sometimes calls an amount a plain number, but it must be checked too.
    money = {c.name if c.row is None else f"lines.{c.name}" for r in readings for c in r.cells if _is_amount(c)}
    single = sorted(n for n in money if not n.startswith("lines."))
    column = sorted(n for n in money if n.startswith("lines."))
    counts = sorted({f"lines.{c.name}" for r in readings for c in r.cells if c.kind == "number" and c.row is not None})
    rates = sorted({c.name for r in readings for c in r.cells if c.kind == "percent" and c.row is None})
    shares = sorted({f"lines.{c.name}" for r in readings for c in r.cells if c.kind == "percent" and c.row is not None})

    def guesses() -> Iterator[Law]:
        yield from (Law(form="same", parts=(a,), result=b) for a, b in combinations(single, 2))
        for form, names in (("plus", single), ("row plus", column)):
            for result in names:
                yield from (
                    Law(form=form, parts=p, result=result) for p in combinations([n for n in names if n != result], 2)
                )
        yield from (Law(form="share", parts=(a, s), result=b) for a, b in permutations(single, 2) for s in rates)
        yield from (Law(form="column sum", parts=(c,), result=s) for c in column for s in single)
        for price, result in permutations(column, 2):
            yield from (Law(form="times", parts=(c, price), result=result) for c in counts)
            yield from (Law(form="taxed", parts=(price, s), result=result) for s in shares)
            yield from (Law(form="discounted", parts=(c, price, s), result=result) for c in counts for s in shares)

    def long_sums() -> Iterator[Law]:
        """Such as net + tax + shipping = total, or net - discount + tax = total."""
        for four in combinations(single, LONG + 1):
            for result in four:
                yield Law(form="plus", parts=tuple(n for n in four if n != result), result=result)
            last = next((n for n in four if "total" in n), four[-1])
            for less in (n for n in four if n != last):
                yield Law(form="plus", parts=(*(n for n in four if n not in (last, less)), f"-{less}"), result=last)

    found: list[Law] = []
    for law in chain(guesses(), long_sums()):
        terms = {law.result, *(p.removeprefix("-") for p in law.parts)}
        if len(law.parts) == LONG and law.form == "plus":
            if any(_covers(f, law, terms) for f in found):
                continue  # only says again what shorter sums say already
            if not any(all(one.get(n) for n in terms) for one, _ in pages):
                continue
        if law.form == "plus" and _holds_with_gaps(law, pages):
            law = law.model_copy(update={"gaps": True})
        exact = law.model_copy(update={"exact": True})
        witnesses, holds, to_the_cent = 0, True, True
        for one, rows in pages:
            sides = list(_sides(law, one, rows))
            holds = holds and all(law.allows(a - b, len(rows)) for a, b, _ in sides)
            to_the_cent = to_the_cent and all(exact.allows(a - b, len(rows)) for a, b, _ in sides)
            witnesses += any(tested for _, _, tested in sides)
        if holds and witnesses >= MIN_WITNESSES:
            found.append(exact if to_the_cent else law)
    # A percentage is rounded in each row, so the sum of such a column can be a cent off on some later page.
    rounded = {law.result for law in found if law.form in ("taxed", "discounted")}
    for _ in column:  # net plus rounded tax is rounded too
        rounded |= {law.result for law in found if law.form == "row plus" and rounded & set(law.parts)}
    found = [
        law.model_copy(update={"exact": False}) if law.form == "column sum" and law.parts[0] in rounded else law
        for law in found
    ]
    return found + _date_order(readings) + _repeats(readings)


def _covers(shorter: Law, law: Law, terms: set[str]) -> bool:
    names = {shorter.result, *shorter.parts}
    if (
        shorter.form == "same"
    ):  # two equal taxes, both added, still make a new sum. Only when they cancel out they do not
        return names <= terms and not names <= set(law.parts)
    return shorter.form == "plus" and names <= terms


def _holds_with_gaps(law: Law, pages: list[tuple[Numbers, list[Numbers]]]) -> bool:
    """Whether some samples leave out a part of this sum, and it is true for them all the same."""
    names = [p.removeprefix("-") for p in law.parts]
    short = [one for one, _ in pages if law.result in one and 0 < sum(n in one for n in names) < len(names)]
    open_to_gaps = law.model_copy(update={"gaps": True})
    sides = [side for one in short for side in _sides(open_to_gaps, one, [])]
    return bool(sides) and all(law.allows(left - right, 0) for left, right, _ in sides)


def _date_order(readings: list[Reading]) -> list[Law]:
    days = [{c.name: c.value for c in r.cells if c.kind == "date" and c.row is None and c.value} for r in readings]
    # A date that is the same on every sample, such as the day of printing, proves nothing about order.
    names = [n for n in sorted(set().union(*days)) if len({d.get(n) for d in days}) > 1]
    laws = []
    for first, last in permutations(names, 2):
        both = [(d[first], d[last]) for d in days if first in d and last in d]
        if len(both) >= MIN_DAYS and all(a <= b for a, b in both) and any(a < b for a, b in both):  # type: ignore[operator]
            laws.append(Law(form="not after", parts=(first,), result=last))
    return laws


def _repeats(readings: list[Reading]) -> list[Law]:
    """Dates in the table that always equal a date outside it."""
    kinds = {(c.name, c.row is None) for r in readings for c in r.cells if c.kind == "date"}
    laws = []
    for column in sorted(n for n, single in kinds if not single):
        for name in sorted(n for n, single in kinds if single):
            pairs = [({c.value for c in r.cells if c.name == column and c.row is not None},
                      {c.value for c in r.cells if c.name == name and c.row is None}) for r in readings]  # fmt: skip
            different = {next(iter(one)) for _, one in pairs if one}
            if len(pairs) >= MIN_DAYS and len(different) > 1 and all(rows == one for rows, one in pairs):
                laws.append(Law(form="repeats", parts=(f"lines.{column}",), result=name))
    return laws
